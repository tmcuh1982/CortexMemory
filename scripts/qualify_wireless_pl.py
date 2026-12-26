"""Offline rehearsal only. No robot SDK, sensors, sockets or physical commands."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from uuid import uuid4

from cortexmemory import Fact, Store, Unavailable
from cortexmemory.service import Device, Policy, Service, SimulatedPhone


class FailedCheck(Exception):
    """Only fixed check names may reach the report."""


def check(ok, name):
    if not ok:
        raise FailedCheck(name)


def denied(name, operation, *args, **kwargs):
    try:
        operation(*args, **kwargs)
    except Unavailable:
        return
    raise FailedCheck(name)


def rehearse():
    device = Device(name="demo-pl", site="PL", room="lab")
    name = device.name
    policy = Policy(person="demo", homes={"PL"}, recording=True, writable_homes={"PL"})
    samples = []
    with TemporaryDirectory() as work:
        path = Path(work) / "simulation.sqlite"
        with Store(path) as db:
            service = Service(db)
            service.configure(policy)
            key = service.provision(device)
            phone = SimulatedPhone(service, "demo")

            def login():
                public = service.start(name, key, "PL")
                check(service.session_binding(public).person is None, "public_start")
                denied("public_search", service.search, public)
                phone.pair(name, service.pairing_code(public))
                return service.exchange(public)

            session = login()
            check(
                service.session_binding(session).site == "PL"
                and device.timezone == "Europe/Warsaw",
                "site",
            )
            private = phone.create(
                name,
                Fact(text="PRIVATE_CANARY", source="fixture"),
                uuid4(),
                confirmed=True,
            )
            code = phone.approve_read(name, private.id)
            check(phone.read(name, code, private.id) == private, "phone_read")
            denied("replay", phone.read, name, code, private.id)
            denied("private_voice", service.enqueue, session, private.id)

            fact = Fact(text="A" * 40 + "SECOND_FRAGMENT", source="fixture")
            local = service.create(session, fact, uuid4(), scope="home", confirmed=True)
            for _ in range(100):
                start = perf_counter_ns()
                result = service.search(session)
                samples.append(perf_counter_ns() - start)
                check(result == [local], "filtered_search")

            service.enqueue(session, local.id)
            check(service.speak(session) == "A" * 40, "first_fragment")
            code = phone.approve_read(name, private.id)
            service.set_private(name, True)
            denied("interrupt_voice", service.speak, session)
            denied("interrupt_phone", phone.read, name, code, private.id)
            locked = login()
            denied(
                "private_write",
                service.create,
                locked,
                Fact(text="BLOCKED", source="fixture"),
                uuid4(),
                scope="home",
                confirmed=True,
            )
            service.set_private(name, False)
            denied("stale_session", service.search, locked)
            current = login()
            check(service.speak(current) is None, "queue_purged")
            check(service.search(current) == [local], "no_private_write")
            service.enqueue(current, local.id)
            service.disconnect("PL")
            denied("offline_voice", service.speak, current)
            denied("offline_start", service.start, name, key, "PL")
            denied(
                "offline_write",
                service.create,
                current,
                fact,
                uuid4(),
                scope="home",
                confirmed=True,
            )
            service.revoke_device(name)
            service.reconnect("PL")
            denied("revoked_session", service.search, current)
            denied("revoked_key", service.start, name, key, "PL")

        with Store(path) as reopened:
            restarted = Service(reopened)
            denied("restart_token", restarted.search, current)
            denied("restart_key", restarted.start, name, key, "PL")
            restarted.configure(policy)
            fresh = restarted.provision(device)
            denied("site_mismatch", restarted.start, name, fresh, "BE")
            denied("suspended", restarted.start, name, fresh, "PL")
            public = restarted.start(name, restarted.provision(device), "PL")
            check(
                restarted.session_binding(public).person is None,
                "restart_public",
            )
            denied("restart_search", restarted.search, public)
            paired = SimulatedPhone(restarted, "demo")
            paired.pair(name, restarted.pairing_code(public))
            restored = restarted.exchange(public)
            check(restarted.search(restored) == [local], "restart_integrity")
            check(restarted.speak(restored) is None, "restart_voice")

    return {
        "mode": "offline_simulation",
        "site": "PL",
        "physical_qualified": False,
        "software": "passed",
        "local_search": {
            "samples": len(samples),
            "p95_ms": round(sorted(samples)[94] / 1_000_000, 4),
        },
        "hardware_pending": [
            "device_identity",
            "independent_stop",
            "camera",
            "microphone",
            "motors",
            "audio",
            "phone_binding",
            "network_acl",
            "power_cycle",
        ],
        "physical_ms": {"transcription": None, "processing": None, "synthesis": None},
    }


def main():
    try:
        report = rehearse()
    except FailedCheck as exc:
        report = {
            "mode": "offline_simulation",
            "physical_qualified": False,
            "software": "failed",
            "check": str(exc),
        }
    except Exception:  # noqa: BLE001 - Do not print raw data or credentials.
        report = {
            "mode": "offline_simulation",
            "physical_qualified": False,
            "software": "error",
        }
    print(json.dumps(report, indent=2))
    return int(report["software"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
