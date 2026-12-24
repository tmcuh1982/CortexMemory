"""Simulate reverting all local files and Keychain entries. No real disks or keys."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from cortexmemory import (
    Access,
    Fact,
    Store,
    Unavailable,
    external,
    keychain,
    maintenance,
)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    folder = tmp_path / "independent"
    folder.mkdir(mode=0o700)
    local = tmp_path / "mac"
    local.mkdir(mode=0o700)
    items = {}

    def simulated(account, new, *, update=False):
        if new is not None:
            if update != (account in items):
                raise Unavailable
            items[account] = new
        if account not in items:
            raise Unavailable
        return items[account]

    volume = uuid4()
    monkeypatch.setattr(keychain, "external_volume", lambda *_: volume)
    monkeypatch.setattr(keychain, "_item", simulated)
    return local, folder, items


def grant():
    return Access(
        person="demo",
        site="BE",
        device="test",
        private_channel=True,
        recording=True,
        expires=datetime.now(UTC) + timedelta(minutes=5),
    )


def test_full_mac_rollback(lab):
    local, folder, items = lab
    active = local / "active.db"
    register = local / "recovery.db"
    vault = keychain.mac_vault("demo", register, create=True, external=folder)
    a = grant()
    erased = Fact(text="secret-702", source="test")
    op = uuid4()
    with Store(active, vault=vault) as db:
        item = db.create(a, erased, op, confirmed=True)
        other = db.create(a, Fact(text="keep", source="test"), uuid4(), confirmed=True)
        snapshot = maintenance.daily(vault, active, folder)
    prior = active.read_bytes(), register.read_bytes(), items.copy()
    with Store(active, vault=vault) as db:
        db.forget(a, item.id, 1, confirmed=True)
    for path in folder.iterdir():
        assert erased.text.encode() not in path.read_bytes()
    active.write_bytes(prior[0])
    register.write_bytes(prior[1])
    items.clear()
    items.update(prior[2])
    old = keychain.mac_vault("demo", register, external=folder)
    with pytest.raises(Unavailable):
        Store(active, vault=old)
    with pytest.raises(Unavailable):
        maintenance.daily(old, active, folder)
    target = local / "restored.db"
    with pytest.raises(Unavailable):
        old.restore(snapshot, target)
    with pytest.raises(Unavailable):
        keychain.mac_vault("demo", register)
    fresh = local / "new-register.db"
    old.recover_register(snapshot, fresh)
    recovered = keychain.mac_vault("demo", fresh, external=folder)
    recovered.restore(snapshot, target)
    with Store(target, vault=recovered) as db:
        assert db.search(a) == [other]
        with pytest.raises(Unavailable):
            db.create(a, erased, op, confirmed=True)


def test_missing_or_replayed_disk(lab):
    local, folder, items = lab
    register = local / "recovery.db"
    vault = keychain.mac_vault("demo", register, create=True, external=folder)
    anchor = folder / "demo.cmreplica"
    with Store(local / "active.db", vault=vault) as db:
        a = grant()
        item = db.create(a, Fact(text="demo", source="test"), uuid4(), confirmed=True)
        archive = maintenance.daily(vault, local / "active.db", folder)
        old = anchor.read_bytes()
        db.forget(a, item.id, 1, confirmed=True)
        current = items.copy()
        anchor.write_bytes(old)
        with pytest.raises(Unavailable):
            vault.recover_register(archive, local / "bad.db")
        assert items == current
        anchor.write_bytes(old[:-1])
        with pytest.raises(Unavailable):
            vault.recover_register(archive, local / "corrupt.db")
        anchor.rename(folder / "offline")
        with pytest.raises(Unavailable):
            db.search(a)
        with pytest.raises(Unavailable):
            keychain.mac_vault("demo", register, external=folder)
        assert not anchor.exists()


def test_physical_volume(tmp_path, monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace

    home = tmp_path / "mac"
    mount = tmp_path / "external"
    mount.mkdir()
    folder = mount / "private"
    folder.mkdir()
    original = Path.stat

    def stat(path, *args, **kwargs):
        if path == home:
            return SimpleNamespace(st_dev=-1)
        if path == mount.parent:
            return SimpleNamespace(st_dev=-2)
        return original(path, *args, **kwargs)

    uid = uuid4()
    info = {
        "MountPoint": str(mount),
        "Internal": False,
        "WritableVolume": True,
        "VolumeUUID": str(uid),
        "APFSPhysicalStores": [{"APFSPhysicalStore": "disk7s2"}],
    }

    def diskutil(command, *args):
        return info if command == "info" else {"AllDisks": ["disk7", "disk7s2"]}

    monkeypatch.setattr(external, "_diskutil", diskutil)
    monkeypatch.setattr(Path, "stat", stat)
    assert external.external_volume(home, folder) == uid
    info["Internal"] = True
    with pytest.raises(Unavailable):
        external.external_volume(home, folder)
    info["Internal"] = False
    info["APFSPhysicalStores"] = [{"APFSPhysicalStore": "disk2s1"}]
    with pytest.raises(Unavailable):
        external.external_volume(home, folder)


def test_recovery_command(lab, monkeypatch):
    import sys

    local, folder, _ = lab
    output = local / "restored"
    output.mkdir(mode=0o700)
    vault = keychain.mac_vault(
        "demo", local / "recovery.db", create=True, external=folder
    )
    a = grant()
    with Store(local / "active.db", vault=vault) as db:
        item = db.create(a, Fact(text="test", source="demo"), uuid4(), confirmed=True)
        archive = maintenance.daily(vault, local / "active.db", folder)
        db.forget(a, item.id, 1, confirmed=True)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "maintenance",
            "recover",
            "demo",
            str(local),
            str(folder),
            "--archive",
            str(archive),
            "--output",
            str(output),
        ],
    )
    assert maintenance.main() == 0
    assert maintenance.main() == 1
    with Store(
        output / "active.db",
        vault=keychain.mac_vault("demo", output / "recovery.db", external=folder),
    ) as db:
        assert db.search(a) == []
