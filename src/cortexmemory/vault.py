"""Encrypted local simulation. One trusted writer, independent recovery journal."""

import os
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest, token_bytes
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel

from . import Unavailable
from .external import Replica
from .witness import FileWitness, Witness


class _Journal(BaseModel):
    # Minimal SQLite tombstones also prevent retries for post-snapshot creations.
    forgotten: dict[str, tuple[str, str, str, str]] = {}
    removed: set[UUID] = set()
    sequence: int = 0


def _publish(path: Path, payload: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(payload)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, path)


class Vault:
    """Bind one database and its separate journal to an externally held key."""

    def __init__(
        self,
        key: bytes,
        journal: Path,
        *,
        witness: Witness | None = None,
        replica: Replica | None = None,
    ) -> None:
        if not isinstance(key, bytes) or len(key) != 32:
            raise Unavailable
        self._cipher = AESGCM(key)
        self.path = journal
        self.replica = replica
        self.witness = (
            witness
            if witness is not None
            else FileWitness(journal.with_name(journal.name + ".cmwitness"))
        )

    def _seal(self, label: bytes, data: bytes) -> bytes:
        nonce = token_bytes(12)
        return nonce + self._cipher.encrypt(nonce, data, label)

    def _open(self, label: bytes, data: bytes) -> bytes:
        try:
            return self._cipher.decrypt(data[:12], data[12:], label)
        except (InvalidTag, ValueError):
            raise Unavailable from None

    def _label(self, db: sqlite3.Connection, kind: bytes) -> bytes:
        row = db.execute("SELECT lineage FROM vault_state WHERE id=1").fetchone()
        if not row:
            raise Unavailable
        return b"CM1/" + kind + bytes(row[0])

    def bind(self, db: sqlite3.Connection) -> None:
        fresh = not db.execute("SELECT 1 FROM vault_state").fetchone()
        if fresh:
            if self.path.exists():
                raise Unavailable
            self.path.touch(mode=0o600, exist_ok=False)
        elif not self.path.is_file():
            raise Unavailable
        if db.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
            raise Unavailable
        db.execute("ATTACH DATABASE ? AS recovery", (str(self.path),))
        if db.execute("PRAGMA recovery.journal_mode").fetchone()[0] != "delete":
            raise Unavailable
        with db:
            db.execute("BEGIN IMMEDIATE")
            if fresh:
                db.execute(
                    "INSERT INTO vault_state VALUES(1,?,NULL,0)", (uuid4().bytes,)
                )
                db.execute(
                    "CREATE TABLE recovery.state(id INTEGER PRIMARY KEY, payload BLOB NOT NULL)"
                )
                from .simulation import Mailbox

                self._save(db, _Journal(), Mailbox().dump())
            self.check(db)
            self.read_mail(db)

    def _verified_payload(self, db: sqlite3.Connection) -> bytes:
        row = db.execute("SELECT payload FROM recovery.state WHERE id=1").fetchone()
        if (
            not row
            or not isinstance(row[0], bytes)
            or not compare_digest(self.witness.read(), sha256(row[0]).digest())
            or (
                self.replica is not None
                and not compare_digest(self.replica.read(), row[0])
            )
        ):
            raise Unavailable
        return row[0]

    def journal(self, db: sqlite3.Connection) -> _Journal:
        payload = self._verified_payload(db)
        return _Journal.model_validate_json(
            self._open(self._label(db, b"journal"), payload)
        )

    def check(self, db: sqlite3.Connection) -> _Journal:
        state = self.journal(db)
        if (
            state.sequence
            != db.execute("SELECT sequence FROM vault_state").fetchone()[0]
        ):
            raise Unavailable
        return state

    def _save(self, db: sqlite3.Connection, state: _Journal, mail: bytes) -> None:
        previous = (
            sha256(self._verified_payload(db)).digest() if state.sequence else None
        )
        state.sequence += 1
        db.execute("UPDATE vault_state SET sequence=?", (state.sequence,))
        self._store_mail(db, mail)
        payload = self._seal(
            self._label(db, b"journal"), state.model_dump_json().encode()
        )
        db.execute("INSERT OR REPLACE INTO recovery.state VALUES(1,?)", (payload,))
        # Advance before committing SQLite. A crash in this interval must block
        # reopening the older state, even if it costs availability.
        if self.replica:
            self.replica.advance(previous, payload)
        self.witness.advance(previous, sha256(payload).digest())

    def forget(self, db: sqlite3.Connection, key: UUID) -> None:
        state = self.check(db)
        state.forgotten[str(key)] = db.execute(
            "SELECT owner,operation,site,scope FROM memories WHERE id=?", (str(key),)
        ).fetchone()
        self._save(db, state, self.read_mail(db))

    def _mail_label(self, db: sqlite3.Connection) -> bytes:
        sequence = db.execute("SELECT sequence FROM vault_state WHERE id=1").fetchone()[
            0
        ]
        return self._label(db, b"mail") + str(sequence).encode()

    def read_mail(self, db: sqlite3.Connection) -> bytes:
        row = db.execute("SELECT mail FROM vault_state WHERE id=1").fetchone()
        if row[0] is None:
            raise Unavailable
        return self._open(self._mail_label(db), row[0])

    def write_mail(
        self, db: sqlite3.Connection, data: bytes, removed: set[UUID]
    ) -> None:
        state = self.check(db)
        state.removed.update(removed)
        self._save(db, state, data)

    def _store_mail(self, db: sqlite3.Connection, data: bytes) -> None:
        payload = self._seal(self._mail_label(db), data)
        db.execute("UPDATE vault_state SET mail=?", (payload,))

    def backup(self, db: sqlite3.Connection, path: Path) -> None:
        self.check(db)
        self.read_mail(db)
        with closing(sqlite3.connect(":memory:")) as snapshot:
            db.backup(snapshot)
            _publish(path, self._seal(b"CM1/backup", snapshot.serialize()))

    def verify_archive(self, archive: Path, lineage: bytes) -> None:
        raw = self._open(b"CM1/backup", archive.read_bytes())
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(raw)
            if db.execute("SELECT lineage FROM vault_state WHERE id=1").fetchone() != (
                lineage,
            ):
                raise Unavailable
            self.read_mail(db)
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise Unavailable

    def recover_register(self, archive: Path, destination: Path) -> None:
        """Offline only. Rebuild a fresh journal after restoring the host."""
        if not self.replica or destination.exists() or destination.is_symlink():
            raise Unavailable
        external = self.replica.read()
        latest = sha256(external).digest()
        previous = self.witness.read()
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(self._open(b"CM1/backup", archive.read_bytes()))
            label = self._label(db, b"journal")
            state = _Journal.model_validate_json(self._open(label, external))
            if (
                state.sequence
                < db.execute("SELECT sequence FROM vault_state WHERE id=1").fetchone()[
                    0
                ]
            ):
                raise Unavailable
            if not compare_digest(previous, latest):
                # The local witness must authenticate an actual predecessor.
                with closing(
                    sqlite3.connect(
                        self.path.absolute().as_uri() + "?mode=ro", uri=True
                    )
                ) as old:
                    row = old.execute("SELECT payload FROM state WHERE id=1").fetchone()
                if not row or not compare_digest(previous, sha256(row[0]).digest()):
                    raise Unavailable
                prior = _Journal.model_validate_json(self._open(label, row[0]))
                if (
                    prior.sequence >= state.sequence
                    or not prior.removed <= state.removed
                    or not prior.forgotten.items() <= state.forgotten.items()
                ):
                    raise Unavailable
        with closing(sqlite3.connect(":memory:")) as rebuilt:
            with rebuilt:
                rebuilt.execute(
                    "CREATE TABLE state(id INTEGER PRIMARY KEY, payload BLOB NOT NULL)"
                )
                rebuilt.execute("INSERT INTO state VALUES(1,?)", (external,))
            if not compare_digest(self.replica.read(), external):
                raise Unavailable
            if not compare_digest(previous, latest):
                self.witness.advance(previous, latest)
            _publish(destination, rebuilt.serialize())

    def restore(self, archive: Path, destination: Path) -> None:
        """Offline only. Never publish an unfiltered or overwritten database."""
        from .simulation import Mailbox

        if not self.path.is_file() or destination.exists():
            raise Unavailable
        raw = self._open(b"CM1/backup", archive.read_bytes())
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(raw)
            db.execute("PRAGMA secure_delete=ON")
            db.execute("ATTACH DATABASE ? AS recovery", (str(self.path),))
            with db:
                db.execute("BEGIN IMMEDIATE")
                state = self.journal(db)
                if (
                    state.sequence
                    < db.execute("SELECT sequence FROM vault_state").fetchone()[0]
                ):
                    raise Unavailable
                for key, fields in state.forgotten.items():
                    db.execute("DELETE FROM revisions WHERE id=?", (key,))
                    db.execute(
                        "INSERT OR REPLACE INTO memories VALUES(?,?,?,?,?,0)",
                        (key, *fields),
                    )
                mail = Mailbox()
                mail.load(self.read_mail(db))
                mail.filter_restored(state.removed)
                db.execute("UPDATE vault_state SET sequence=?", (state.sequence,))
                self._store_mail(db, mail.dump())
                if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise Unavailable
            _publish(destination, db.serialize())
