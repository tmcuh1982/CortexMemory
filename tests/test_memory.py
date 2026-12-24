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
