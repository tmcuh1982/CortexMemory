"""One-shot Mac qualification. No production paths, network or permanent service."""

import argparse
import platform
import sqlite3
import subprocess
import sys
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
from uuid import uuid4

from cortexmemory import Access, Fact, Store, Unavailable
from cortexmemory.keychain import KeychainError, mac_vault
from cortexmemory.maintenance import daily, plan
from cortexmemory.vault import Vault


def cleanup(account: str) -> None:
    result = subprocess.run(
        [
            "/usr/bin/security",
            "delete-generic-password",
            "-s",
            "local.cortexmemory.vault.v1",
            "-a",
            account,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Nettoyage à vérifier pour {account}")


def exercise(root: Path, native: bool) -> None:
    path = root / "active.db"
    journal = root / "recovery.db"
    folder = root / "backups"
    folder.mkdir(mode=0o700)
    account = "probe-" + uuid4().hex
    grant = Access(
        device="sim",
        person="test",
        site="PL",
        recording=True,
        private_channel=True,
        expires=datetime.now(UTC) + timedelta(minutes=5),
    )
    with ExitStack() as stack:
        if native:
            vault = mac_vault(account, journal, create=True)
            stack.callback(cleanup, account)
        else:
            vault = Vault(token_bytes(32), journal)
        with Store(path, vault=vault) as db:
            if native:
                stack.callback(cleanup, "checkpoint." + account)
            item = db.create(
                grant,
                Fact(text="synthetic", source="qualification"),
                uuid4(),
                confirmed=True,
            )
            archive = daily(vault, path, folder)
            old = journal.read_bytes()
            db.forget(grant, item.id, 1, confirmed=True)
        if native:
            vault = mac_vault(account, journal)
        with Store(path, vault=vault) as db:
            if db.search(grant):
                raise Unavailable
        latest = journal.read_bytes()
        restored = root / "restore.db"
        journal.write_bytes(old)
        try:
            vault.restore(archive, restored)
        except Unavailable:
            pass
        else:
            raise RuntimeError("Ancien registre accepté")
        journal.write_bytes(latest)
        vault.restore(archive, restored)
        with Store(restored, vault=vault) as db:
            if db.search(grant):
                raise Unavailable
        subprocess.run(
            ["/usr/bin/plutil", "-lint", "-"],
            input=plan(account, root, folder),
            check=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--keychain",
        action="store_true",
        help="Use and remove two temporary synthetic Keychain records",
    )
    args = parser.parse_args()
    if sys.platform != "darwin":
        return 1
    print(
        "macOS",
        platform.mac_ver()[0],
        platform.machine(),
        "Python",
        platform.python_version(),
        "SQLite",
        sqlite3.sqlite_version,
    )
    try:
        with TemporaryDirectory() as tmp:
            exercise(Path(tmp), args.keychain)
    except KeychainError as exc:
        print("Trousseau indisponible, OSStatus", exc.args[0])
        return 1
    print(
        "Coffre, sauvegarde locale, rejet du registre périmé, restauration et plist validés."
    )
    print(
        "Trousseau temporaire nettoyé."
        if args.keychain
        else "Témoin fichier uniquement."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
