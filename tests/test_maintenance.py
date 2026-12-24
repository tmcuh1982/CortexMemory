"""Synthetic archives only. No Keychain operations or launchd changes."""

import plistlib
import sys
from datetime import UTC, date, datetime, timedelta
from secrets import token_bytes
from uuid import uuid4

import pytest

from cortexmemory import Access, Fact, Store, Unavailable, keychain, maintenance
from cortexmemory.vault import Vault


def test_mac_vault(monkeypatch, tmp_path, capsys):
    items = {}

    def simulated(account, new):
        if new is not None:
            if account in items:
                raise Unavailable
            items[account] = new
        if account not in items:
            raise Unavailable
        return items[account]

    monkeypatch.setattr(keychain, "_item", simulated)
    journal = tmp_path / "recovery.db"
    with pytest.raises(Unavailable):
        keychain.mac_vault("demo", journal)
    assert not items
    vault = keychain.mac_vault("demo", journal, create=True)
    with pytest.raises(Unavailable):
        keychain.mac_vault("demo", journal, create=True)
    with Store(tmp_path / "active.db", vault=vault):
        pass
    with Store(tmp_path / "active.db", vault=keychain.mac_vault("demo", journal)):
        pass
    items["demo"] = b"short"
    with pytest.raises(Unavailable):
        keychain.mac_vault("demo", journal)
    assert capsys.readouterr() == ("", "")


@pytest.fixture
def setup(tmp_path):
    folder = tmp_path / "archives"
    folder.mkdir(mode=0o700)
    path = tmp_path / "active.db"
    vault = Vault(token_bytes(32), tmp_path / "recovery.db")
    with Store(path, vault=vault):
        pass
    return vault, path, folder


def test_daily_and_retention(setup, tmp_path):
    vault, path, folder = setup
    archive = maintenance.daily(vault, path, folder)
    payload = archive.read_bytes()
    past = archive.with_name(
        archive.name[:-19] + str(date.today() - timedelta(days=30)) + ".cmbackup"
    )
    archive.rename(past)
    other = folder / "other.cmbackup"
    other.write_bytes(b"untouched")
    assert maintenance.daily(vault, path, folder) == archive
    assert not past.exists() and other.read_bytes() == b"untouched"
    assert archive.read_bytes() != payload
    assert archive.stat().st_mode & 0o077 == 0
    before = archive.stat().st_ino
    maintenance.daily(vault, path, folder)
    assert before == archive.stat().st_ino
    vault.restore(archive, tmp_path / "recovered.db")


def test_daily_refuses_unsafe_or_corrupt(setup):
    vault, path, folder = setup
    folder.chmod(0o755)
    with pytest.raises(Unavailable):
        maintenance.daily(vault, path, folder)
    folder.chmod(0o700)
    archive = maintenance.daily(vault, path, folder)
    past = archive.with_name(archive.name[:-19] + "2001-01-01.cmbackup")
    past.write_bytes(archive.read_bytes())
    past.chmod(0o600)
    archive.write_bytes(b"broken")
    with pytest.raises(Unavailable):
        maintenance.daily(vault, path, folder)
    assert past.exists()


def test_plan_and_same_volume(setup, monkeypatch):
    _, path, folder = setup
    plan = plistlib.loads(maintenance.plan("demo", path.parent, folder))
    assert plan["StartCalendarInterval"] == {"Hour": 3, "Minute": 15}
    assert plan["ProgramArguments"] == [
        sys.executable,
        "-I",
        "-m",
        "cortexmemory.maintenance",
        "run",
        "demo",
        str(path.parent),
        str(folder),
    ]
    monkeypatch.setattr(
        maintenance, "mac_vault", lambda *_: pytest.fail("Unexpected secret access")
    )
    monkeypatch.setattr(
        sys, "argv", ["maintenance", "run", "demo", str(path.parent), str(folder)]
    )
    assert maintenance.main() == 1


@pytest.mark.skipif(sys.platform != "darwin", reason="CoreFoundation requires macOS")
def test_native_bridge_with_intercepted_security(monkeypatch):
    # Load native constants and use real CFData. Replace both Keychain calls.
    import ctypes as c
    from unittest.mock import Mock

    load = c.CDLL
    cf = load("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    security = load("/System/Library/Frameworks/Security.framework/Security")
    cf.CFDictionaryGetValue.argtypes = [c.c_void_p, c.c_void_p]
    cf.CFDictionaryGetValue.restype = c.c_void_p

    def field(query, name):
        return cf.CFDictionaryGetValue(query, c.c_void_p.in_dll(security, name))

    synthetic = token_bytes(32)

    def add(query, _):
        data = field(query, "kSecValueData")
        assert c.string_at(cf.CFDataGetBytePtr(data), 32) == synthetic
        assert (
            field(query, "kSecAttrSynchronizable")
            == c.c_void_p.in_dll(cf, "kCFBooleanFalse").value
        )
        return 0

    def read(query, result):
        assert (
            field(query, "kSecUseAuthenticationUI")
            == c.c_void_p.in_dll(security, "kSecUseAuthenticationUIFail").value
        )
        c.cast(result, c.POINTER(c.c_void_p))[0] = cf.CFDataCreate(None, synthetic, 32)
        return 0

    def update(query, changes):
        assert field(query, "kSecAttrAccount")
        data = field(changes, "kSecValueData")
        assert c.string_at(cf.CFDataGetBytePtr(data), 32) == synthetic
        return 0

    security.SecItemUpdate = Mock(side_effect=update)
    security.SecItemAdd = Mock(side_effect=add)
    security.SecItemCopyMatching = Mock(side_effect=read)
    monkeypatch.setattr(
        c, "CDLL", lambda path: cf if path.endswith("/CoreFoundation") else security
    )
    assert keychain._item("checkpoint.demo", synthetic, update=True) == synthetic
    with pytest.raises(Unavailable):
        keychain._item("demo", synthetic, update=True)
    assert keychain._item("demo", synthetic) == synthetic
    assert keychain._item("demo", None) == synthetic
    security.SecItemCopyMatching.side_effect = None
    security.SecItemCopyMatching.return_value = -25308
    with pytest.raises(Unavailable):
        keychain._item("demo", None)


def test_keychain_witness(monkeypatch, tmp_path):
    items = {}

    def simulated(account, new, *, update=False):
        if new is not None:
            if update != (account in items):
                raise Unavailable
            items[account] = new
        if account not in items:
            raise Unavailable
        return items[account]

    monkeypatch.setattr(keychain, "_item", simulated)
    register = tmp_path / "recovery.db"
    path = tmp_path / "active.db"
    vault = keychain.mac_vault("demo", register, create=True)
    with Store(path, vault=vault) as db:
        old = items.copy()
        grant = Access(
            person="demo",
            device="robot",
            site="BE",
            private_channel=True,
            recording=True,
            expires=datetime.now(UTC) + timedelta(minutes=1),
        )
        item = db.create(
            grant, Fact(text="demo", source="test"), uuid4(), confirmed=True
        )
        db.forget(grant, item.id, 1, confirmed=True)
    assert items["demo"] == old["demo"]
    assert items["checkpoint.demo"] != old["checkpoint.demo"]
    with Store(path, vault=keychain.mac_vault("demo", register)):
        pass
    items.pop("checkpoint.demo")
    with pytest.raises(Unavailable):
        Store(path, vault=keychain.mac_vault("demo", register))
    assert "checkpoint.demo" not in items
