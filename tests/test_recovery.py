"""No sockets, no user data, fresh ephemeral keys."""

import sqlite3
from secrets import token_bytes
from uuid import uuid4

import pytest

from cortexmemory import Fact, Store, Unavailable
from cortexmemory.service import Device, Policy, Service, SimulatedPhone
from cortexmemory.simulation import Deposit
from cortexmemory.vault import Vault

marker = "MESSAGE_INTERSITE_702"
note = Fact(text="SOUVENIR_914", source="test")


def message():
    return Deposit(
        recipient="recipient",
        destination="PL",
        text=marker,
        confirmed=True,
        operation=uuid4(),
    )


def login(service, site, person, key):
    phone = SimulatedPhone(service, person)
    public = service.start(site, key, site)
    phone.pair(site, service.pairing_code(public))
    return phone, service.exchange(public)


def lab(db):
    service = Service(db)
    service.configure(
        Policy(
            person="recipient",
            homes={"PL"},
            inbox=True,
            message_receive={"PL"},
            message_receipt={"PL"},
        )
    )
    service.configure(
        Policy(
            person="sender",
            message_send={"BE"},
            homes={"BE"},
            writable_homes={"BE"},
            deletable_homes={"BE"},
            recording=True,
        )
    )
    keys = {
        site: service.provision(Device(name=site, site=site, room="test"))
        for site in ("BE", "PL")
    }
    phone, pl = login(service, "PL", "recipient", keys["PL"])
    _, be = login(service, "BE", "sender", keys["BE"])
    return service, phone, pl, be, keys


def test_recovery(tmp_path):
    path = tmp_path / "active.db"
    journal = tmp_path / "recovery.db"
    archive = tmp_path / "snapshot.cmbackup"
    restored = tmp_path / "restored.db"
    key = token_bytes(32)
    vault = Vault(key, journal)
    first, second = message(), message()
    op = uuid4()
    with Store(path, vault=vault) as db:
        service, _, _, be, _ = lab(db)
        gone = service.create(be, note, op, scope="home", confirmed=True)
        keep = service.create(
            be, Fact(text="reste", source="test"), uuid4(), scope="home", confirmed=True
        )
        a = service.send(be, first)
        b = service.send(be, second)
        db.backup(archive)
    for file in (path, journal, archive):
        assert marker.encode() not in file.read_bytes()
        assert key not in file.read_bytes()
    assert note.text.encode() not in archive.read_bytes()
    with Store(path, vault=Vault(key, journal)) as db:
        service, phone, _, be, _ = lab(db)
        assert service.send(be, first) == a
        assert phone.receive("PL").id == a
        service.forget(be, gone.id, 1, confirmed=True)
    with Store(path, vault=vault) as db:
        _, phone, _, _, _ = lab(db)
        assert phone.acknowledged("PL", a)
    vault.restore(archive, restored)
    with Store(restored, vault=vault) as db:
        service, phone, _, be, _ = lab(db)
        assert service.search(be) == [keep]
        with pytest.raises(Unavailable):
            service.history(be, gone.id)
        with pytest.raises(Unavailable):
            service.create(be, note, op, scope="home", confirmed=True)
        with pytest.raises(Unavailable):
            service.send(be, first)
        assert phone.receive("PL").id == b
        assert phone.receive("PL") is None
    assert note.text.encode() not in restored.read_bytes()


def test_refuse_tampering(tmp_path):
    path = tmp_path / "active.db"
    journal = tmp_path / "recovery.db"
    archive = tmp_path / "archive"
    target = tmp_path / "new.db"
    vault = Vault(token_bytes(32), journal)
    with Store(path, vault=vault) as db:
        service, _, _, be, _ = lab(db)
        service.send(be, message())
        db.backup(archive)
    for wrong in [None, Vault(token_bytes(32), journal)]:
        with pytest.raises(Unavailable):
            Store(path, vault=wrong)
    with pytest.raises(Unavailable):
        vault.restore(archive, path)
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE vault_state SET mail=randomblob(80)")
    conn.close()
    with pytest.raises(Unavailable):
        Store(path, vault=vault)
    original = archive.read_bytes()
    archive.write_bytes(original[:-1])
    with pytest.raises(Unavailable):
        vault.restore(archive, target)
    archive.write_bytes(original)
    journal.rename(tmp_path / "lost.db")
    with pytest.raises(Unavailable):
        vault.restore(archive, target)
    assert not target.exists()


def test_partition(tmp_path):
    vault = Vault(token_bytes(32), tmp_path / "recovery.db")
    with Store(tmp_path / "active.db", vault=vault) as db:
        service, phone, pl, be, keys = lab(db)
        service.disconnect("PL")
        item = service.send(be, message())
        with pytest.raises(Unavailable):
            phone.receive("PL")
        with pytest.raises(Unavailable):
            service.start("PL", keys["PL"], "PL")
        service.reconnect("PL")
        with pytest.raises(Unavailable):
            service.search(pl)
        phone, _ = login(service, "PL", "recipient", keys["PL"])
        assert phone.receive("PL").id == item
        service.disconnect("BE")
        with pytest.raises(Unavailable):
            service.send(be, message())
        service.revoke_device("BE")
        service.reconnect("BE")
        with pytest.raises(Unavailable):
            login(service, "BE", "sender", keys["BE"])
        assert phone.receive("PL") is None


def test_revoke_and_restore(tmp_path):
    vault = Vault(token_bytes(32), tmp_path / "recovery.db")
    archive = tmp_path / "snapshot.cmbackup"
    restored = tmp_path / "restored.db"
    with Store(tmp_path / "live.db", vault=vault) as db:
        service, _, _, be, _ = lab(db)
        service.send(be, message())
        db.backup(archive)
        service.disconnect("PL")
        service.revoke_person("recipient")
    vault.restore(archive, restored)
    with Store(restored, vault=vault) as db:
        _, phone, _, _, _ = lab(db)
        assert phone.receive("PL") is None


def test_reject_stale_journal(tmp_path):
    path = tmp_path / "active.db"
    journal = tmp_path / "journal.db"
    vault = Vault(token_bytes(32), journal)
    archive = tmp_path / "snapshot.cmbackup"
    with Store(path, vault=vault) as db:
        service, _, _, be, _ = lab(db)
        old = journal.read_bytes()
        service.send(be, message())
        db.backup(archive)
    journal.write_bytes(old)
    with pytest.raises(Unavailable):
        Store(path, vault=vault)
    with pytest.raises(Unavailable):
        vault.restore(archive, tmp_path / "new.db")


def test_matched_rollback(tmp_path):
    from cortexmemory.maintenance import daily

    db_path = tmp_path / "active.db"
    register = tmp_path / "recovery.db"
    snapshot = tmp_path / "original.cmbackup"
    restored = tmp_path / "restore.db"
    key = token_bytes(32)
    vault = Vault(key, register)
    with Store(db_path, vault=vault) as db:
        service, _, _, be, _ = lab(db)
        gone = service.create(be, note, uuid4(), scope="home", confirmed=True)
        db.backup(snapshot)
    before = db_path.read_bytes(), register.read_bytes()
    with Store(db_path, vault=vault) as db:
        service, _, _, be, _ = lab(db)
        service.forget(be, gone.id, 1, confirmed=True)
    latest = register.read_bytes()
    db_path.write_bytes(before[0])
    register.write_bytes(before[1])
    reopened = Vault(key, register)
    with pytest.raises(Unavailable):
        Store(db_path, vault=reopened)
    with pytest.raises(Unavailable):
        reopened.restore(snapshot, restored)
    with pytest.raises(Unavailable):
        daily(reopened, db_path, tmp_path)
    assert not restored.exists()
    register.write_bytes(latest)
    reopened.restore(snapshot, restored)
    with Store(restored, vault=reopened) as db:
        service, _, _, be, _ = lab(db)
        assert not service.search(be)


def test_missing_witness_and_failed_advance(tmp_path, monkeypatch):
    path = tmp_path / "active.db"
    vault = Vault(token_bytes(32), tmp_path / "journal.db")
    with Store(path, vault=vault) as db:
        service, _, _, be, _ = lab(db)
        row = service.create(be, note, uuid4(), scope="home", confirmed=True)

        def fail(*args):
            raise Unavailable

        monkeypatch.setattr(vault.witness, "advance", fail)
        with pytest.raises(Unavailable):
            service.forget(be, row.id, 1, confirmed=True)
        assert service.current(be, row.id) == row
        vault.witness.path.rename(tmp_path / "lost")
        with pytest.raises(Unavailable):
            service.current(be, row.id)
        with pytest.raises(Unavailable):
            db.backup(tmp_path / "denied.cmbackup")
    with pytest.raises(Unavailable):
        Store(path, vault=vault)
    assert not vault.witness.path.exists()


def test_crash_after_witness_update(tmp_path, monkeypatch):
    path = tmp_path / "active.db"
    vault = Vault(token_bytes(32), tmp_path / "journal.db")
    with Store(path, vault=vault) as db:
        service, _, _, be, _ = lab(db)
        item = service.create(be, note, uuid4(), scope="home", confirmed=True)
        advance = vault.witness.advance

        def crash(previous, latest):
            advance(previous, latest)
            raise RuntimeError

        monkeypatch.setattr(vault.witness, "advance", crash)
        with pytest.raises(RuntimeError):
            service.forget(be, item.id, 1, confirmed=True)
        with pytest.raises(Unavailable):
            service.search(be)
    with pytest.raises(Unavailable):
        Store(path, vault=vault)


def test_reject_alternate_authenticated_branch(tmp_path):
    """Two genuine journal ciphertexts at the same sequence are not interchangeable."""
    from cortexmemory.witness import FileWitness

    key = token_bytes(32)
    path = tmp_path / "active.db"
    register = tmp_path / "register.db"
    witness = tmp_path / "witness"
    vault = Vault(key, register, witness=FileWitness(witness))
    with Store(path, vault=vault):
        pass
    other = tmp_path / "branch"
    other.mkdir()
    for source in (path, register, witness):
        (other / source.name).write_bytes(source.read_bytes())
    fork = Vault(key, other / register.name, witness=FileWitness(other / witness.name))
    for db_path, branch in [(path, vault), (other / path.name, fork)]:
        with Store(db_path, vault=branch) as db:
            service, _, _, be, _ = lab(db)
            service.send(be, message())
    register.write_bytes((other / register.name).read_bytes())
    with pytest.raises(Unavailable):
        Store(path, vault=vault)
