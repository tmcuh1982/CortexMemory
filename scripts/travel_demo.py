"""One fictional traveller, one phone, two independent robot sessions. Offline."""

from contextlib import ExitStack
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
from uuid import uuid4

from cortexmemory import Fact, Store, Unavailable
from cortexmemory.pilot import Pilot, Profile
from cortexmemory.service import (
    Device,
    PersonalProfile,
    Policy,
    Service,
    SimulatedPhone,
)
from cortexmemory.vault import Vault


def check(ok):
    if not ok:
        raise RuntimeError("Échec du contrôle de mobilité")


def refuse(operation, *args):
    try:
        operation(*args)
    except Unavailable:
        return
    raise RuntimeError("Accès inattendu")


def travel(root, stack):
    person = "traveller"
    key = token_bytes(32)
    policy = Policy(
        person=person,
        homes={"PL", "BE"},
        writable_homes={"PL", "BE"},
        common=True,
        common_write=True,
        recording=True,
    )

    def boot():
        stack.close()
        db = stack.enter_context(
            Store(root / "demo.sqlite", vault=Vault(key, root / "register.sqlite"))
        )
        authority = Service(db)
        authority.configure(policy)
        return authority

    service = boot()
    credential = service.enroll_phone(person, confirmed=True)
    iphone = service.resume_phone(person, credential)

    def pilot():
        return Pilot(service, Profile(name="Demo", voice="v1", tone="calme"))

    def login(site):
        device_key = service.provision(Device(name=site, site=site, room="test"))
        public = service.start(site, device_key, site)
        check(service.session_binding(public).person is None)
        iphone.pair(site, service.pairing_code(public))
        session = service.exchange(public)
        check(service.session_binding(session).person == person)
        return session

    def personal():
        return iphone.profile(service.authorize_personal(iphone, person))

    def remember(session, text, scope="home"):
        return service.create(
            session,
            Fact(text=text, source="demo"),
            uuid4(),
            scope=scope,
            confirmed=True,
        )

    pl = login("PL")
    change = PersonalProfile(language="pl", preferred_name="Demo Traveller")
    saved = iphone.update_profile(
        service.authorize_personal(iphone, person, change), confirmed=True
    )
    coffee = iphone.create(
        "PL", Fact(text="Café sans sucre", source="demo"), uuid4(), confirmed=True
    )
    polish = remember(pl, "Garage PL")
    shared = remember(pl, "Soirée jeux", "shared")
    check(pilot().identity(pl)[3] == saved.language and saved == personal())
    refuse(service.enqueue, pl, coffee.id)
    old = iphone.approve_read("PL", coffee.id)
    pending = service.authorize_personal(iphone, person)
    service = boot()
    iphone = service.resume_phone(person, credential)
    refuse(iphone.profile, pending)
    print("Pologne · profil créé, souvenir privé réservé au téléphone")

    # Germany is narrative context only. No country is passed to the authority.
    refuse(service.search, pl)
    refuse(iphone.read, "PL", old, coffee.id)
    check(personal() == saved)
    check(
        iphone.personal_memory(service.authorize_personal(iphone, person, coffee.id))
        == coffee
    )
    for item in (polish, shared):
        refuse(
            iphone.personal_memory, service.authorize_personal(iphone, person, item.id)
        )
    print(
        "Allemagne · même profil sans robot, aucun accès aux foyers par le canal personnel"
    )

    service = boot()
    iphone = service.resume_phone(person, credential)
    be = login("BE")
    check(personal() == saved and pilot().identity(be)[3] == saved.language)
    check(service.current(be, shared.id) == shared)
    refuse(service.current, be, polish.id)
    refuse(service.current, be, coffee.id)
    refuse(iphone.read, "BE", old, coffee.id)
    check(iphone.read("BE", iphone.approve_read("BE", coffee.id), coffee.id) == coffee)
    belgian = remember(be, "Garage BE")
    service = boot()
    iphone = service.resume_phone(person, credential)
    refuse(service.search, be)
    print(
        "Belgique · nouvelle session, profil inchangé, seuls les faits autorisés sont visibles"
    )

    back = login("PL")
    check(personal() == saved and service.current(back, polish.id) == polish)
    refuse(service.current, back, belgian.id)
    check(service.current(back, shared.id) == shared)
    service.revoke_phone(iphone)
    refuse(service.search, back)
    service = boot()
    refuse(service.resume_phone, person, credential)
    refuse(service.authorize_personal, SimulatedPhone(service, person), person)
    print(
        "Retour en Pologne · foyers séparés, téléphone révoqué refusé après redémarrage"
    )


def main():
    with TemporaryDirectory() as work, ExitStack() as stack:
        travel(Path(work), stack)


if __name__ == "__main__":
    main()
