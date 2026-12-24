"""Interactive offline demonstration. Only synthetic memories are used."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from uuid import uuid4

from cortexmemory import Conflict, Fact, Store, Unavailable
from cortexmemory.obsidian import Projection
from cortexmemory.pilot import Pilot, Profile
from cortexmemory.service import Device, Policy, Service, SimulatedPhone


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", choices=("BE", "PL"), default="PL")
    parser.add_argument("--scope", choices=("home", "shared"), default="home")
    parser.add_argument(
        "--web",
        action="store_true",
        help="Ouvrir le téléphone simulé dans le navigateur local",
    )
    args = parser.parse_args()
    site = args.site
    with TemporaryDirectory() as work, Store(Path(work) / "demo.db") as db:
        service = Service(db)
        service.configure(
            Policy(
                person="demo",
                homes={site},
                recording=True,
                writable_homes={site},
                correctable_homes={site},
                common=True,
                common_write=True,
                common_correct=True,
                obsidian_homes={site},
                obsidian_shared={site},
            )
        )
        key = service.provision(Device(name="sim", site=site, room="test"))
        phone = SimulatedPhone(service, "demo")
        public = service.start("sim", key, site)
        phone.pair("sim", service.pairing_code(public))
        session = service.exchange(public)
        pilot = Pilot(service, Profile(name="Demo", voice="v1", tone="calme"))
        phone.create(
            "sim", Fact(text="PRIVATE_CANARY", source="test"), uuid4(), confirmed=True
        )
        items = []
        for fact in (
            Fact(
                text="Prévoir du café." if site == "BE" else "Kupić kawę.",
                source="demo",
            ),
            Fact(text="Organiser une soirée jeux.", source="demo", kind="decision"),
        ):
            items.append(
                service.create(session, fact, uuid4(), scope=args.scope, confirmed=True)
            )
        root = Path(mkdtemp(prefix="obsidian-demo-")).resolve() / "CortexMemory"
        with Projection(service, session, root, scope=args.scope, pilot=pilot) as view:
            print("Dossier temporaire à ouvrir dans Obsidian")
            print(root)
            print(
                "Ouvrir Index.md. Fermer le coffre avant de quitter. Expiration après cinq minutes."
            )
            try:
                if args.web:
                    from cortexmemory.phone_web import run_phone

                    run_phone(phone, view, tuple(item.id for item in items))
                    return
                while (
                    input(
                        "Entrée pour examiner les modifications, q pour quitter > "
                    ).strip()
                    != "q"
                ):
                    for item in items:
                        try:
                            review = phone.review_correction(view, item.id)
                            if review is None:
                                continue
                            original = review.original
                            print(
                                "Téléphone simulé",
                                original.scope,
                                original.site,
                                "v",
                                original.version,
                            )
                            print("Avant", ascii(original.fact.text))
                            print("Après", ascii(review.proposal.fact.text))
                            choice = input(
                                "60 s maximum. OUI pour valider, NON pour rejeter, Entrée pour différer > "
                            )
                            if choice == "OUI":
                                result = phone.approve_correction(
                                    view, review, confirmed=True
                                )
                                print("Correction enregistrée, version", result.version)
                                view.sync()
                            elif choice == "NON":
                                phone.reject_correction(view, review)
                                print("Proposition rejetée.")
                            else:
                                break
                        except (Conflict, Unavailable):
                            print(
                                "Correction indisponible. Vérifier la version et les droits."
                            )
                            view.sync()
            except (EOFError, KeyboardInterrupt, Unavailable):
                print("Fin de la démonstration ou modification refusée.")


if __name__ == "__main__":
    main()
