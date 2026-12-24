"""Local launchd job for encrypted snapshots of an existing vault."""

import argparse
import os
import plistlib
import re
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from . import Store, Unavailable
from .keychain import mac_vault
from .vault import Vault


def _private(path: Path) -> None:
    meta = path.lstat()
    if path.is_symlink() or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
        raise Unavailable


def daily(vault: Vault, database: Path, folder: Path) -> Path:
    """One verified archive per local calendar day, then bounded cleanup."""
    if vault.replica and vault.replica.path.parent != folder.absolute():
        raise Unavailable
    for path in (database, vault.path, folder):
        _private(path)
    if not folder.is_dir() or not database.is_file() or not vault.path.is_file():
        raise Unavailable
    today = datetime.now().date()
    with closing(
        sqlite3.connect(database.absolute().as_uri() + "?mode=ro", uri=True)
    ) as db:
        db.execute(
            "ATTACH DATABASE ? AS recovery",
            (vault.path.absolute().as_uri() + "?mode=ro",),
        )
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        vault.check(db)
        lineage = bytes(
            db.execute("SELECT lineage FROM vault_state WHERE id=1").fetchone()[0]
        )
        prefix = f"cm-{lineage.hex()}-"
        target = folder / f"{prefix}{today}.cmbackup"
        if not target.exists():
            vault.backup(db, target)
        _private(target)
        vault.verify_archive(target, lineage)
    for old in folder.glob(prefix + "*.cmbackup"):
        match = re.fullmatch(prefix + r"(\d{4}-\d{2}-\d{2})\.cmbackup", old.name)
        if not match or old.is_symlink() or not old.is_file():
            continue
        try:
            day = datetime.strptime(match[1], "%Y-%m-%d").date()
        except ValueError:
            continue
        if day <= today - timedelta(days=30):
            _private(old)
            vault.verify_archive(old, lineage)
            old.unlink()
    return target


def plan(account: str, home: Path, folder: Path) -> bytes:
    return plistlib.dumps(
        {
            "Label": "local.cortexmemory.backup." + account,
            "ProgramArguments": [
                sys.executable,
                "-I",
                "-m",
                "cortexmemory.maintenance",
                "run",
                account,
                str(home.absolute()),
                str(folder.absolute()),
            ],
            "StartCalendarInterval": {"Hour": 3, "Minute": 15},
            "RunAtLoad": True,
            "Umask": 0o077,
        }
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["init", "run", "plan", "recover"])
    parser.add_argument("account")
    parser.add_argument("home", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    home, folder = args.home, args.folder
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", args.account):
        return 1
    if args.command == "plan":
        sys.stdout.buffer.write(plan(args.account, home, folder))
        return 0
    try:
        _private(home)
        _private(folder)
        db = home / "active.db"
        journal = home / "recovery.db"
        if args.command == "recover":
            if not args.archive or not args.output:
                raise Unavailable
            _private(args.output)
            _private(args.archive)
            if (
                not args.output.is_dir()
                or any(args.output.iterdir())
                or args.output.stat().st_dev != home.stat().st_dev
                or args.archive.absolute().parent != folder.absolute()
                or not args.archive.is_file()
            ):
                raise Unavailable
            rebuilt = args.output / "recovery.db"
            vault = mac_vault(args.account, journal, external=folder)
            vault.recover_register(args.archive, rebuilt)
            fresh = mac_vault(args.account, rebuilt, external=folder)
            fresh.restore(args.archive, args.output / "active.db")
        elif args.command == "init":
            if db.exists() or db.is_symlink() or journal.is_symlink():
                raise Unavailable
            with Store(
                db, vault=mac_vault(args.account, journal, create=True, external=folder)
            ):
                pass
        else:
            if home.stat().st_dev == folder.stat().st_dev:
                raise Unavailable
            daily(mac_vault(args.account, journal, external=folder), db, folder)
    except (Unavailable, OSError, sqlite3.Error, ValueError):
        print("Opération CortexMemory indisponible.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
