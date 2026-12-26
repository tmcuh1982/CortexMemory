"""One person across sites. The host alone simulates independent verification."""

import runpy
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from cortexmemory import Conflict, Fact, Store, Unavailable
from cortexmemory.obsidian import Projection
from cortexmemory.pilot import Pilot, Profile
from cortexmemory.service import (
    Device,
    PersonalProfile,
    Policy,
    Service,
    SimulatedPhone,
)


@pytest.fixture
def lab(tmp_path):
    with Store(tmp_path / "lab.sqlite") as db:
        service = Service(db)
        service.configure(
            Policy(
                person="alice",
                homes={"PL", "BE"},
                recording=True,
                obsidian_homes={"BE"},
            )
        )
        service.configure(Policy(person="bob", homes={"BE"}))
        yield service, SimulatedPhone(service, "alice"), SimulatedPhone(service, "bob")


def connect(service, phone, site):
    key = service.provision(Device(name=site, site=site, room="lab"))
    public = service.start(site, key, site)
    phone.pair(site, service.pairing_code(public))
    return service.exchange(public)


def test_same_phone_trip(capsys):
    runpy.run_path(
        str(Path(__file__).parents[1] / "scripts/travel_demo.py"), run_name="__main__"
    )
    output = capsys.readouterr().out
    assert [row.split(" · ")[0] for row in output.splitlines()] == [
        "Pologne",
        "Allemagne",
        "Belgique",
        "Retour en Pologne",
    ]
    assert "Demo Traveller" not in output and "sans sucre" not in output


def test_one_profile_two_robots(lab, tmp_path):
    service, phone, other = lab
    pilot = Pilot(service, Profile(name="Demo", voice="v1", tone="calme"))
    pl = connect(service, phone, "PL")
    be = connect(service, phone, "BE")
    change = PersonalProfile(language="pl", preferred_name="PROFILE_CANARY")
    saved = phone.update_profile(
        service.authorize_personal(phone, "alice", change), confirmed=True
    )
    assert saved.version == 1
    assert pilot.identity(pl)[3] == pilot.identity(be)[3] == "pl"
    assert other.profile(service.authorize_personal(other, "bob")) == PersonalProfile(
        language="fr"
    )
    with Projection(service, be, tmp_path / "view", scope="home", pilot=pilot) as view:
        assert all(
            "PROFILE_CANARY" not in f.read_text() for f in view.root.rglob("*.md")
        )
    with pytest.raises(Conflict):
        phone.update_profile(
            service.authorize_personal(phone, "alice", change), confirmed=True
        )
    with pytest.raises(Unavailable):
        other.update_profile(
            service.authorize_personal(other, "bob", change), confirmed=True
        )
    assert "PROFILE_CANARY" not in repr(saved)
    service.configure(Policy(person="alice", homes={"PL"}, recording=True))
    assert phone.profile(service.authorize_personal(phone, "alice")) == saved
    with pytest.raises(Unavailable):
        pilot.identity(be)


def test_personal_grant_is_scoped(lab):
    service, phone, other = lab
    pl = connect(service, phone, "PL")
    item = phone.create(
        "PL", Fact(text="secret", source="demo"), uuid4(), confirmed=True
    )
    service.end(pl)
    second = SimulatedPhone(service, "alice")
    with pytest.raises(Unavailable):
        service.authorize_personal(other, "alice")
    code = service.authorize_personal(phone, "alice", item.id)
    with pytest.raises(Unavailable):
        second.personal_memory(code)
    assert phone.personal_memory(code) == item
    with pytest.raises(Unavailable):
        phone.personal_memory(code)
    with pytest.raises(Unavailable):
        other.personal_memory(service.authorize_personal(other, "bob", item.id))
    with pytest.raises(Unavailable):
        phone.profile(service.authorize_personal(phone, "alice", item.id))
    with pytest.raises(Unavailable):
        phone.update_profile(
            service.authorize_personal(phone, "alice", PersonalProfile(language="de"))
        )
    assert phone.profile(service.authorize_personal(phone, "alice")).language == "fr"
    with pytest.raises(ValidationError):
        Device(name="DE", site="DE", room="lab")


@pytest.mark.parametrize("event", ["expire", "revoke", "replace", "policy"])
def test_stale_personal_authorization(lab, event):
    service, phone, _ = lab
    code = service.authorize_personal(phone, "alice")
    if event == "expire":
        service._personal_grants[phone] = replace(
            service._personal_grants[phone], expires=datetime.now(UTC)
        )
    elif event == "replace":
        service.authorize_personal(phone, "alice")
    else:
        if event == "revoke":
            service.revoke_person("alice")
            with pytest.raises(Unavailable):
                service.authorize_personal(phone, "alice")
        service.configure(Policy(person="alice"))
    with pytest.raises(Unavailable):
        phone.profile(code)


def test_lost_phone_does_not_remove_person(lab):
    service, first, _ = lab
    second = SimulatedPhone(service, "alice")
    pl = connect(service, first, "PL")
    be = connect(service, second, "BE")
    saved = first.update_profile(
        service.authorize_personal(first, "alice", PersonalProfile(language="de")),
        confirmed=True,
    )
    old = service.authorize_personal(first, "alice")
    surviving = service.authorize_personal(second, "alice")
    service.revoke_phone(first)
    with pytest.raises(Unavailable):
        first.profile(old)
    with pytest.raises(Unavailable):
        service.authorize_personal(first, "alice")
    with pytest.raises(Unavailable):
        service.search(pl)
    assert service.session_binding(be).person == "alice"
    assert second.profile(surviving) == saved
    with pytest.raises(Unavailable):
        connect(service, first, "PL")


def test_stale_code_preserves_current_grant(lab):
    service, phone, _ = lab
    old = service.authorize_personal(phone, "alice")
    fresh = service.authorize_personal(phone, "alice")
    with pytest.raises(Unavailable):
        phone.profile(old)
    assert phone.profile(fresh).language == "fr"
