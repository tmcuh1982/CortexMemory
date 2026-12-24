"""Offline simulations with independent device and phone credentials."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from cortexmemory import Access, Fact, Store, Unavailable
from cortexmemory.service import Device, Policy, Service

note = Fact(text="Lait", source="simulation")
owner = Policy(
    person="demo",
    homes={"PL", "BE"},
    writable_homes={"PL"},
    common=True,
    common_write=True,
    recording=True,
)


@pytest.fixture
def setup(tmp_path):
    with Store(tmp_path / "demo.db") as db:
        service = Service(db)
        service.configure(owner)

        def start(site):
            key = service.provision(Device(name=site, site=site, room="test"))
            return service.start(site, key, site)

        yield service, start("PL"), start("BE"), db


def add(service, request, scope="home"):
    return service.create(request, note, uuid4(), scope=scope, confirmed=True)


def test_device_and_session(setup):
    service, public, other, _ = setup
    with pytest.raises(Unavailable):
        service.search(public)
    with pytest.raises(Unavailable):
        service.elevate(public, "guest")
    pl = service.elevate(public, "demo")
    be = service.elevate(other, "demo")
    local = add(service, pl)
    common = add(service, pl, "shared")
    assert service.search(pl) == [common, local]
    assert service.search(be) == [common]
    for invalid in [public, replace(be, token=pl.token), replace(pl, key=be.key)]:
        with pytest.raises(Unavailable):
            service.search(invalid)
    with pytest.raises(Unavailable):
        add(service, be)
    with pytest.raises(Unavailable):
        service.history(be, local.id)
    service.start("PL", pl.key, "PL")
    with pytest.raises(Unavailable):
        service.search(pl)
    assert service.search(be) == [common]
    service.end(be)
    with pytest.raises(Unavailable):
        service.search(be)


def test_site_and_revocation(setup):
    service, public, other, _ = setup
    pl = service.elevate(public, "demo")
    be = service.elevate(other, "demo")
    with pytest.raises(Unavailable):
        service.start("PL", pl.key, "BE")
    with pytest.raises(Unavailable):
        service.start("PL", pl.key, "PL")
    key = service.provision(Device(name="PL", site="PL", room="test"))
    with pytest.raises(Unavailable):
        service.search(pl)
    pl = service.elevate(service.start("PL", key, "PL"), "demo")
    assert service.search(pl) == []
    service.revoke_person("demo")
    for session in [pl, be]:
        with pytest.raises(Unavailable):
            add(service, session, "shared")


@pytest.mark.parametrize("scope", ["home", "shared"])
def test_read_only(setup, scope):
    service, public, _, _ = setup
    pl = service.elevate(public, "demo")
    item = add(service, pl, scope)
    service.configure(Policy(person="demo", homes={"PL"}, common=True, recording=True))
    with pytest.raises(Unavailable):
        service.search(pl)
    reader = service.elevate(service.start("PL", pl.key, "PL"), "demo")
    assert service.history(reader, item.id) == [item]
    with pytest.raises(Unavailable):
        add(service, reader, scope)
    with pytest.raises(Unavailable):
        service.correct(reader, item.id, 1, note, confirmed=True)
    with pytest.raises(Unavailable):
        service.forget(reader, item.id, 1, confirmed=True)


def test_phone(setup, monkeypatch):
    service, public, other, db = setup
    now = datetime.now(UTC)

    class Clock:
        @staticmethod
        def now(tz):
            return now

    monkeypatch.setattr("cortexmemory.service.datetime", Clock)
    access = Access(
        device="PL",
        site="PL",
        person="demo",
        private_channel=True,
        recording=True,
        expires=now + timedelta(minutes=5),
    )
    item = db.create(access, note, uuid4(), confirmed=True)
    pl = service.elevate(public, "demo")
    be = service.elevate(other, "demo")
    assert service.search(be) == []
    with pytest.raises(Unavailable):
        service.history(be, item.id)
    with pytest.raises(Unavailable):
        service.approve_read(be, "other", item.id)
    code = service.approve_read(be, "demo", item.id)
    with pytest.raises(Unavailable):
        service.phone_read(pl, code, item.id)
    assert service.phone_read(be, code, item.id) == item
    with pytest.raises(Unavailable):
        service.phone_read(be, code, item.id)
    code = service.approve_read(be, "demo", item.id)
    with pytest.raises(Unavailable):
        service.phone_read(be, code, uuid4())
    code = service.approve_read(be, "demo", item.id)
    now += timedelta(seconds=60)
    with pytest.raises(Unavailable):
        service.phone_read(be, code, item.id)
    assert service.search(be) == []
    now += timedelta(minutes=4)
    with pytest.raises(Unavailable):
        service.search(be)


def test_host_binding_and_shorter_deadline(setup):
    service, public, _, _ = setup
    deadline = datetime.now(UTC) + timedelta(seconds=45)
    limited = service.start("PL", public.key, "PL", expires_at=deadline)
    assert service.session_binding(limited).person is None
    identified = service.elevate(limited, "demo")
    binding = service.session_binding(identified)
    assert (binding.device, binding.site, binding.person) == ("PL", "PL", "demo")
    assert binding.expires == deadline
    assert identified.token not in repr(binding)
    with pytest.raises(Unavailable):
        service.session_binding(limited)
    service.end(identified)
    with pytest.raises(Unavailable):
        service.session_binding(identified)


def test_host_deadline_never_extends_access(setup):
    service, public, _, _ = setup
    now = datetime.now(UTC)
    for invalid in (now, now.replace(tzinfo=None)):
        with pytest.raises(Unavailable):
            service.start("PL", public.key, "PL", expires_at=invalid)
    request = service.start("PL", public.key, "PL", expires_at=now + timedelta(days=1))
    assert service.session_binding(request).expires <= datetime.now(UTC) + timedelta(
        minutes=5
    )
