"""Fresh databases, synthetic credentials, no network or persistent test keys."""

import sqlite3
from contextlib import contextmanager
from dataclasses import replace
from secrets import token_bytes
from uuid import uuid4

import pytest

from cortexmemory import Conflict, Fact, Store, Unavailable
from cortexmemory.service import (
    Device,
    PersonalProfile,
    Policy,
    Service,
    SimulatedPhone,
)
from cortexmemory.vault import Vault

OWNER = "PERSON_MARKER_004"
ALIAS = "PREFERENCE_MARKER_729"
POLICY = Policy(person=OWNER, recording=True, homes={"BE", "PL"}, writable_homes={"PL"})


@pytest.fixture
def key():
    return token_bytes(32)


@contextmanager
def boot(root, key, name="live.db"):
    with Store(root / name, vault=Vault(key, root / "register.db")) as db:
        service = Service(db)
        service.configure(POLICY)
        service.configure(Policy(person="other", homes={"PL"}, recording=True))
        yield service


def enroll(service):
    credential = service.enroll_phone(OWNER, confirmed=True)
    return credential, service.resume_phone(OWNER, credential)


def save(service, phone, version=0, alias=ALIAS):
    change = PersonalProfile(version=version, language="pl", preferred_name=alias)
    return phone.update_profile(
        service.authorize_personal(phone, OWNER, change), confirmed=True
    )


def profile(service, phone):
    return phone.profile(service.authorize_personal(phone, OWNER))


def pair(service, phone, site):
    key = service.provision(Device(name=site, site=site, room="test"))
    public = service.start(site, key, site)
    phone.pair(site, service.pairing_code(public))
    return service.exchange(public)


def test_ciphertext_restart_and_proof(tmp_path, key):
    with boot(tmp_path, key) as s:
        with pytest.raises(Unavailable):
            s.enroll_phone(OWNER)
        credential, phone = enroll(s)
        saved = save(s, phone)
        pending = s.authorize_personal(phone, OWNER)
        s._store.backup(tmp_path / "snapshot.cmbackup")
    for path in tmp_path.iterdir():
        raw = path.read_bytes()
        for value in (OWNER, ALIAS, credential.secret, str(credential.id), pending):
            assert value.encode() not in raw
        assert key not in raw
    assert credential.secret not in repr(credential)
    with boot(tmp_path, key) as s:
        with pytest.raises(Unavailable):
            s.resume_phone("other", credential)
        with pytest.raises(Unavailable):
            s.resume_phone(OWNER, replace(credential, secret="wrong"))
        phone = s.resume_phone(OWNER, credential)
        with pytest.raises(Unavailable):
            phone.profile(pending)
        assert profile(s, phone) == saved
        with pytest.raises(Conflict):
            save(s, phone)
        assert save(s, phone, 1, "Changed").version == 2


def test_revoke_multiple_aliases_and_restore(tmp_path, key):
    archive = tmp_path / "prior.cmbackup"
    with boot(tmp_path, key) as s:
        first, phone = enroll(s)
        second, other = enroll(s)
        alias = s.resume_phone(OWNER, first)
        pl = pair(s, alias, "PL")
        be = pair(s, other, "BE")
        saved = save(s, phone)
        s._store.backup(archive)
        code = s.authorize_personal(alias, OWNER)
        with pytest.raises(Unavailable):
            s.revoke_registration("other", first.id)
        s.revoke_phone(phone)
        with pytest.raises(Unavailable):
            alias.profile(code)
        with pytest.raises(Unavailable):
            s.search(pl)
        assert s.session_binding(be).person == OWNER
        assert profile(s, other) == saved
    Vault(key, tmp_path / "register.db").restore(archive, tmp_path / "recovered.db")
    for name in ("live.db", "recovered.db"):
        with boot(tmp_path, key, name) as s:
            with pytest.raises(Unavailable):
                s.resume_phone(OWNER, first)
            with pytest.raises(Unavailable):
                pair(s, SimulatedPhone(s, OWNER), "PL")
            assert profile(s, s.resume_phone(OWNER, second)) == saved


def test_archive_before_enrollment_and_person_revocation(tmp_path, key):
    vault = Vault(key, tmp_path / "register.db")
    with boot(tmp_path, key) as s:
        s._store.backup(tmp_path / "empty.cmbackup")
        credential, phone = enroll(s)
        save(s, phone)
        s._store.backup(tmp_path / "full.cmbackup")
    vault.restore(tmp_path / "empty.cmbackup", tmp_path / "old.db")
    with boot(tmp_path, key, "old.db") as s:
        with pytest.raises(Unavailable):
            s.resume_phone(OWNER, credential)
        s.revoke_person(OWNER)
    vault.restore(tmp_path / "full.cmbackup", tmp_path / "new.db")
    with boot(tmp_path, key, "new.db") as s:
        with pytest.raises(Unavailable):
            s.resume_phone(OWNER, credential)
        with pytest.raises(Unavailable):
            pair(s, SimulatedPhone(s, OWNER), "PL")
        _, fresh = enroll(s)
        assert profile(s, fresh) == PersonalProfile(language="fr")


def test_lost_phone_after_reboot_preserves_other_and_site_rights(tmp_path, key):
    with boot(tmp_path, key) as s:
        first, phone = enroll(s)
        second, _ = enroll(s)
        saved = save(s, phone)
        pl = pair(s, phone, "PL")
        item = s.create(
            pl,
            Fact(text="PL_ONLY", source="test"),
            uuid4(),
            scope="home",
            confirmed=True,
        )
    with boot(tmp_path, key) as s:
        assert set(s.registration_ids(OWNER)) == {first.id, second.id}
        assert s.registration_ids("other") == ()
        s.revoke_registration(OWNER, first.id)
        assert s.registration_ids(OWNER) == (second.id,)
    with boot(tmp_path, key) as s:
        with pytest.raises(Unavailable):
            s.resume_phone(OWNER, first)
        good = s.resume_phone(OWNER, second)
        assert profile(s, good) == saved
        assert s.current(pair(s, good, "PL"), item.id) == item
        be = pair(s, good, "BE")
        with pytest.raises(Unavailable):
            s.current(be, item.id)
        with pytest.raises(Unavailable):
            s.create(
                be,
                Fact(text="BE", source="test"),
                uuid4(),
                scope="home",
                confirmed=True,
            )
        s.configure(Policy(person=OWNER, homes={"BE"}, recording=True))
        with pytest.raises(Unavailable):
            s.current(pair(s, good, "PL"), item.id)
        assert profile(s, good) == saved


def test_superseded_profile_not_restored(tmp_path, key):
    with boot(tmp_path, key) as s:
        cred, phone = enroll(s)
        save(s, phone)
        s._store.backup(tmp_path / "old.cmbackup")
        save(s, phone, 1, "Replacement")
    Vault(key, tmp_path / "register.db").restore(
        tmp_path / "old.cmbackup", tmp_path / "restored.db"
    )
    with boot(tmp_path, key, "restored.db") as s:
        assert profile(s, s.resume_phone(OWNER, cred)) == PersonalProfile(language="fr")


@pytest.mark.parametrize("attack", ["rollback", "alter", "missing"])
def test_fail_closed_on_damaged_directory(tmp_path, key, attack):
    with boot(tmp_path, key) as s:
        _, phone = enroll(s)
        before = s._store._db.execute("SELECT payload FROM personal_state").fetchone()[
            0
        ]
        save(s, phone)
    db = sqlite3.connect(tmp_path / "live.db")
    with db:
        if attack == "missing":
            db.execute("DELETE FROM personal_state")
        else:
            db.execute(
                "UPDATE personal_state SET payload=?",
                (before if attack == "rollback" else b"broken",),
            )
    db.close()
    with pytest.raises(Unavailable), boot(tmp_path, key):
        pytest.fail()


def test_no_unencrypted_enrollment(tmp_path):
    with Store(tmp_path / "plain.db") as db:
        s = Service(db)
        s.configure(POLICY)
        with pytest.raises(Unavailable):
            s.enroll_phone(OWNER, confirmed=True)
        save(s, SimulatedPhone(s, OWNER))
    assert ALIAS.encode() not in (tmp_path / "plain.db").read_bytes()


def test_passkey_counter_and_retirement(tmp_path, key):
    from cortexmemory.personal import Passkey
    from cortexmemory.service import PhoneCredential

    record = Passkey(
        person=OWNER,
        origin="https://demo.example",
        peer_hash="a" * 64,
        credential_id="abcd",
        public_key="bc" * 64,
        handle="cc" * 32,
        counter=1,
    )
    archive = tmp_path / "before.cmbackup"
    with boot(tmp_path, key) as s:
        with pytest.raises(Unavailable):
            s.enroll_passkey(record)
        rid = s.enroll_passkey(record, confirmed=True)
        with pytest.raises(Unavailable):
            s.passkey("other", rid)
        with pytest.raises(Unavailable):
            s.resume_phone(OWNER, PhoneCredential(rid, "fake"))
        s._store.backup(archive)
        s._accept_assertion(rid, record, 2)
        with pytest.raises(Unavailable):
            s._accept_assertion(rid, record, 3)
    assert record.public_key.encode() not in (tmp_path / "live.db").read_bytes()
    vault = Vault(key, tmp_path / "register.db")
    vault.restore(archive, tmp_path / "restored.db")
    with boot(tmp_path, key, "restored.db") as s:
        restored = s.passkey(OWNER, rid)
        assert restored.counter == 2
        with pytest.raises(Unavailable):
            s._accept_assertion(rid, restored, 2)
        s.revoke_registration(OWNER, rid)
    vault.restore(archive, tmp_path / "again.db")
    with boot(tmp_path, key, "again.db") as s, pytest.raises(Unavailable):
        s.passkey(OWNER, rid)
