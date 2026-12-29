"""Synthetic households only."""

import sqlite3
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from cortexmemory import Access, Conflict, Fact, Store, Unavailable


def grant(site="PL", person="alice", **kw):
    return Access(
        device="reachy-" + site,
        site=site,
        person=person,
        homes={site},
        common=True,
        common_write=True,
        writable_homes={site},
        correctable_homes={site},
        deletable_homes={site},
        common_correct=True,
        common_delete=True,
        recording=True,
        expires=datetime.now(UTC) + timedelta(minutes=60),
        **kw,
    )


pl = grant()
be = grant("BE")
resident = grant(person="bob")
fact = Fact(text="Café sur la liste", source="demo")
other = Fact(text="Thé", source="correction")


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as db:
        yield db


def add(db, a=pl, scope="shared", op=None):
    return db.create(a, fact, op or uuid4(), scope=scope, confirmed=True)


def test_sites_and_history(tmp_path):
    with Store(tmp_path / "test.db") as left, Store(tmp_path / "test.db") as right:
        home = add(left, scope="home")
        item = add(left)
        assert left.search(resident) == [item, home]
        assert right.search(be, "CAFÉ", origin="PL") == [item]
        assert right.search(be, origin="BE") == []
        edit = right.correct(be, item.id, 1, other, confirmed=True)
        assert edit.site == "PL" and edit.edited_at == "BE"
        with pytest.raises(Conflict):
            left.correct(pl, item.id, 1, fact, confirmed=True)
        assert left.history(pl, item.id) == [edit, item]
    with Store(tmp_path / "test.db") as reopened:
        assert reopened.search(be) == [edit]


def test_private(store):
    phone = grant(private_channel=True)
    item = store.create(phone, fact, uuid4(), confirmed=True)
    assert store.search(grant("BE", private_channel=True)) == [item]
    for denied in [
        pl,
        be,
        resident,
        grant(person="bob", private_channel=True),
        grant(person=None),
    ]:
        assert store.search(denied) == []
        for key in [item.id, uuid4()]:
            with pytest.raises(Unavailable):
                store.history(denied, key)


@pytest.mark.parametrize(
    "a",
    [
        grant(person=None),
        pl.model_copy(update={"expires": datetime.now(UTC)}),
        pl.model_copy(update={"homes": frozenset()}),
        pl.model_copy(update={"common": False}),
    ],
)
def test_denied(store, a):
    add(store)
    assert not store.search(a)
    with pytest.raises(Unavailable):
        add(store, a)


def test_consent(store):
    with pytest.raises(Unavailable):
        store.create(pl, fact, uuid4(), scope="shared")
    with pytest.raises(Unavailable):
        add(store, pl.model_copy(update={"recording": False}))
    with pytest.raises(Unavailable):
        store.create(pl, fact, uuid4(), confirmed=True)
    assert not store.search(pl)


def test_write_controls(store):
    m = add(store)
    with pytest.raises(Unavailable):
        store.correct(resident, m.id, 1, other, confirmed=True)
    with pytest.raises(Unavailable):
        store.forget(resident, m.id, 1, confirmed=True)
    with pytest.raises(Unavailable):
        store.forget(pl, m.id, 1)
    assert store.search(pl) == [m]


def test_replay_and_forget(tmp_path):
    op = uuid4()
    path = tmp_path / "test.db"
    with Store(path) as db:
        m = add(db, op=op)
        for _ in range(3):
            assert add(db, op=op) == m
        with pytest.raises(Conflict):
            db.create(pl, other, op, scope="shared", confirmed=True)
        db.correct(be, m.id, 1, other, confirmed=True)
        with pytest.raises(Conflict):
            db.forget(pl, m.id, 1, confirmed=True)
        db.forget(pl, m.id, 2, confirmed=True)
    with Store(path) as db:
        assert not db.search(pl)
        with pytest.raises(Unavailable):
            add(db, op=op)
    conn = sqlite3.connect(path)
    assert conn.execute("select count(*) from revisions").fetchone() == (0,)
    conn.close()


def test_schema():
    with pytest.raises(ValidationError):
        Fact(text=" ", source="test")
    with pytest.raises(ValidationError):
        Access.model_validate({**pl.model_dump(), "admin": True})


@pytest.mark.parametrize("scope", ["home", "shared"])
def test_deposit_without_read(store, scope):
    writer = Access(
        **{**pl.model_dump(), "readable_homes": set(), "common_read": False}
    )
    op = uuid4()
    item = add(store, writer, scope, op)
    assert store.search(pl) == [item]
    assert not store.search(writer)
    for read in (store.current, store.history):
        with pytest.raises(Unavailable):
            read(writer, item.id)
    with pytest.raises(Unavailable):
        store.correct(writer, item.id, 1, other, confirmed=True)
    with pytest.raises(Unavailable):
        store.forget(writer, item.id, 1, confirmed=True)
    edited = store.correct(pl, item.id, 1, other, confirmed=True)
    with pytest.raises(Unavailable):
        add(store, writer, scope, op)
    assert store.search(pl) == [edited]


def test_share_checks_current_owned_home_revision(store):
    item = add(store, scope="home")
    allowed = pl.model_copy(update={"shareable_homes": frozenset({"PL"})})
    store.check_share(allowed, item.id, 1, confirmed=True)
    assert not store.search(be)
    for denied in (
        pl,
        allowed.model_copy(update={"person": "bob"}),
        allowed.model_copy(update={"recording": False}),
        allowed.model_copy(update={"common_write": False}),
    ):
        with pytest.raises(Unavailable):
            store.check_share(denied, item.id, 1, confirmed=True)
    with pytest.raises(Unavailable):
        store.check_share(allowed, item.id, 1)
    with pytest.raises(Conflict):
        store.check_share(allowed, item.id, 2, confirmed=True)


@pytest.mark.parametrize("scope", ["home", "shared"])
def test_edit_rights_are_distinct(store, scope):
    item = add(store, scope=scope)
    no_edit = pl.model_copy(
        update={"correctable_homes": frozenset(), "common_correct": False}
    )
    no_delete = pl.model_copy(
        update={"deletable_homes": frozenset(), "common_delete": False}
    )
    with pytest.raises(Unavailable):
        store.correct(no_edit, item.id, 1, other, confirmed=True)
    store.correct(no_delete, item.id, 1, other, confirmed=True)
    with pytest.raises(Unavailable):
        store.forget(no_delete, item.id, 2, confirmed=True)
    store.forget(no_edit, item.id, 2, confirmed=True)


def test_encrypted_history_and_restore(tmp_path):
    from secrets import token_bytes

    from cortexmemory.vault import Vault

    key = token_bytes(32)
    path = tmp_path / "active.db"
    register = tmp_path / "register.db"
    archive = tmp_path / "backup"
    restored = tmp_path / "restored.db"
    vault = Vault(key, register)
    owner = grant(person="OWNER_MARKER_897", private_channel=True)
    old = Fact(text="HISTORY_MARKER_781", source="SOURCE_MARKER_745")
    new = Fact(text="CURRENT_MARKER_634", source="edited")
    op = uuid4()
    with Store(path, vault=vault) as db:
        item = db.create(owner, old, op, scope="home", confirmed=True)
        edit = db.correct(owner, item.id, 1, new, confirmed=True)
        private = db.create(
            owner,
            Fact(text="PRIVATE_MARKER_733", source="test"),
            uuid4(),
            confirmed=True,
        )
        shared = add(db, owner)
        assert db._db.execute("select count(*) from revisions").fetchone() == (0,)
        assert db._db.execute("select count(*) from memories").fetchone() == (0,)
        db.backup(archive)
    with Store(path, vault=Vault(key, register)) as db:
        assert db.history(owner, item.id) == [edit, item]
        assert db.search(be) == [shared]
        assert db.search(resident) == [shared, edit]
        assert db._personal_memory(owner.person, private.id) == private
        with pytest.raises(Unavailable):
            db.history(be, item.id)
        with pytest.raises(Unavailable):
            db._personal_memory("bob", private.id)
        db.forget(owner, item.id, 2, confirmed=True)
    vault.restore(archive, restored)
    with Store(restored, vault=vault) as db:
        assert db.search(owner) == [shared, private]
        with pytest.raises(Unavailable):
            db.history(owner, item.id)
        with pytest.raises(Unavailable):
            db.create(owner, old, op, scope="home", confirmed=True)
    for file in tmp_path.iterdir():
        raw = file.read_bytes()
        for marker in (
            old.text,
            old.source,
            new.text,
            private.fact.text,
            owner.person,
            owner.device,
            str(op),
            str(item.id),
        ):
            assert marker.encode() not in raw


def test_reject_memory_swaps(tmp_path):
    from secrets import token_bytes

    from cortexmemory.vault import Vault

    key = token_bytes(32)
    vault = Vault(key, tmp_path / "journal")
    path = tmp_path / "active"

    def snapshot(db):
        return db._db.execute("SELECT revision,payload FROM memory_state").fetchone()

    with Store(
        tmp_path / "other", vault=Vault(key, tmp_path / "other-journal")
    ) as other_db:
        foreign = snapshot(other_db)
    with Store(path, vault=vault) as db:
        item = add(db)
        prior = snapshot(db)
        db.correct(pl, item.id, 1, other, confirmed=True)
        revision, payload = snapshot(db)
        for values in (
            foreign,
            prior,
            (revision, payload[:-1] + bytes([payload[-1] ^ 1])),
            (revision, b"{}"),
        ):
            with db._db:
                db._db.execute("UPDATE memory_state SET revision=?,payload=?", values)
            with pytest.raises(Unavailable):
                db.search(pl)
            with pytest.raises(Unavailable):
                db.backup(tmp_path / "bad")
    with pytest.raises(Unavailable):
        Store(path, vault=vault)
    assert not (tmp_path / "bad").exists()


def test_explicit_migration(tmp_path):
    from secrets import token_bytes

    from cortexmemory.vault import Vault

    key = token_bytes(32)
    vault = Vault(key, tmp_path / "journal")
    source = tmp_path / "old"
    target = tmp_path / "new"
    op = uuid4()
    with Store(tmp_path / "sim") as sim:
        item = add(sim, op=op)
        edit = sim.correct(pl, item.id, 1, other, confirmed=True)
    with Store(source, vault=vault) as db, db._db as sql:
        state = vault.check(sql)
        state.memory_revision = None
        vault._save(sql, state, vault.read_mail(sql))
        sql.execute("DROP TABLE memory_state")
        sql.execute(
            "INSERT INTO memories VALUES(?,?,?,?,?,2)",
            (str(item.id), item.owner, str(op), item.site, item.scope),
        )
        for m in (item, edit):
            sql.execute(
                "INSERT INTO revisions VALUES(?,?,?)",
                (str(m.id), m.version, m.model_dump_json()),
            )
    prior = source.read_bytes()
    assert fact.text.encode() in prior
    with pytest.raises(Unavailable):
        Store(source, vault=vault)
    vault.migrate_memories(source, target)
    assert source.read_bytes() == prior
    with pytest.raises(Unavailable):
        vault.migrate_memories(source, target)
    archive = tmp_path / "legacy.cmbackup"
    archive.write_bytes(vault._seal(b"CM1/backup", prior))
    with Store(target, vault=vault) as db:
        assert db.history(be, item.id) == [edit, item]
        assert add(db, op=op) == edit
        db.forget(pl, item.id, 2, confirmed=True)
    vault.restore(archive, tmp_path / "filtered")
    with Store(tmp_path / "filtered", vault=vault) as db:
        assert db.search(pl) == []
    for file in (target, tmp_path / "filtered"):
        assert fact.text.encode() not in file.read_bytes()
        assert other.text.encode() not in file.read_bytes()


def test_simulation_has_no_plaintext_fallback(tmp_path, monkeypatch):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    from cortexmemory import memory_storage

    path = tmp_path / "simulation.db"
    with Store(path) as db:
        item = add(db)
    original = path.read_bytes()
    assert fact.text.encode() not in original and str(item.id).encode() not in original
    with monkeypatch.context() as context:
        context.setattr(
            memory_storage, "_simulator", AESGCM(AESGCM.generate_key(bit_length=256))
        )
        with pytest.raises(Unavailable):
            Store(path)
    assert path.read_bytes() == original
    with Store(path) as db:
        assert db.current(be, item.id) == item


def test_reject_mixed_storage(tmp_path):
    from secrets import token_bytes

    from cortexmemory.vault import Vault

    vault = Vault(token_bytes(32), tmp_path / "journal")
    path = tmp_path / "mixed"
    with Store(path, vault=vault) as db:
        item = add(db)
        with db._db:
            db._db.execute(
                "INSERT INTO revisions VALUES(?,?,?)",
                (str(item.id), 1, item.model_dump_json()),
            )
        with pytest.raises(Unavailable):
            db.search(pl)
        with pytest.raises(Unavailable):
            db.backup(tmp_path / "archive")
    with pytest.raises(Unavailable):
        Store(path, vault=vault)
    assert not (tmp_path / "archive").exists()
