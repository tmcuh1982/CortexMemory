"""Encrypted local simulation. One trusted writer, independent recovery journal."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest, token_bytes
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel

from . import Memory, Unavailable
from . import memory_storage as storage
from .external import Replica
from .personal import Directory, Passkey
from .witness import FileWitness, Witness


class _Journal(BaseModel):
    # Minimal SQLite tombstones also prevent retries for post-snapshot creations.
    forgotten: dict[str, tuple[str, str, str, str]] = {}
    removed: set[UUID] = set()
    sequence: int = 0
    retired: set[UUID] = set()
    managed: set[str] = set()
    counters: dict[UUID, int] = {}
    phones: dict[UUID, str] = {}
    profiles: dict[str, UUID] = {}
    directory_revision: UUID | None = None
    memory_revision: UUID | None = None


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
        if not storage.present(db):
            raise Unavailable
        if fresh:
            if db.execute("SELECT 1 FROM memory_state").fetchone():
                raise Unavailable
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

                state = _Journal(memory_revision=uuid4())
                with closing(storage.workspace()) as work:
                    self._store_memories(db, work, state)
                self._save(db, state, Mailbox().dump())
            self._read_directory(db, self.check(db))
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

    def _store_memories(
        self, db: sqlite3.Connection, work: sqlite3.Connection, state: _Journal
    ) -> None:
        revision = state.memory_revision or UUID(int=0)
        label = self._label(db, b"memories/") + revision.bytes
        storage.put(db, revision, self._seal(label, work.serialize()))

    def _unpack_memories(
        self, db: sqlite3.Connection, work: sqlite3.Connection
    ) -> UUID:
        revision, data = storage.get(db)
        label = self._label(db, b"memories/") + revision.bytes
        storage.unpack(work, self._open(label, data))
        return revision

    def load_memories(self, db: sqlite3.Connection, work: sqlite3.Connection) -> None:
        state = self.check(db)
        if self._unpack_memories(db, work) != (state.memory_revision or UUID(int=0)):
            raise Unavailable

    def save_memories(
        self, db: sqlite3.Connection, work: sqlite3.Connection, forgotten: UUID | None
    ) -> None:
        state = self.check(db)
        if forgotten is not None:
            state.forgotten[str(forgotten)] = work.execute(
                "SELECT owner,operation,site,scope FROM memories WHERE id=? AND current=0",
                (str(forgotten),),
            ).fetchone()
        state.memory_revision = uuid4()
        self._store_memories(db, work, state)
        self._save(db, state, self.read_mail(db))

    def _restore_memories(self, db: sqlite3.Connection, state: _Journal) -> None:
        with closing(storage.workspace()) as work:
            self._unpack_memories(db, work)
            for key, fields in state.forgotten.items():
                work.execute("DELETE FROM revisions WHERE id=?", (key,))
                work.execute(
                    "INSERT OR REPLACE INTO memories VALUES(?,?,?,?,?,0)",
                    (key, *fields),
                )
            self._store_memories(db, work, state)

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

    def _read_directory(self, db: sqlite3.Connection, state: _Journal) -> Directory:
        if state.directory_revision is None:
            return Directory()
        try:
            row = db.execute(
                "SELECT payload FROM personal_state WHERE id=1 AND revision=?",
                (str(state.directory_revision),),
            ).fetchone()
            if not row or not isinstance(row[0], bytes):
                raise Unavailable
            data = self._open(
                self._label(db, b"personal/") + state.directory_revision.bytes, row[0]
            )
            result = Directory.model_validate_json(data)
        except (sqlite3.Error, ValueError):
            raise Unavailable from None
        result.filter_restored(state.retired)
        for key, entry in result.phones.items():
            if isinstance(entry, Passkey):
                # An older archive must never lower a signature counter.
                if key not in state.counters or entry.counter > state.counters[key]:
                    raise Unavailable
                result.phones[key] = entry.model_copy(
                    update={"counter": state.counters[key]}
                )
        if any(
            state.phones.get(key) != record.person or record.person not in state.managed
            for key, record in result.phones.items()
        ) or any(
            state.profiles.get(person) != profile.revision
            for person, profile in result.profiles.items()
        ):
            raise Unavailable
        return result

    def _store_directory(
        self, db: sqlite3.Connection, state: _Journal, directory: Directory
    ) -> None:
        if state.directory_revision is None:
            raise Unavailable
        db.execute(
            "CREATE TABLE IF NOT EXISTS personal_state(id INTEGER PRIMARY KEY,revision TEXT NOT NULL,payload BLOB NOT NULL)"
        )
        payload = self._seal(
            self._label(db, b"personal/") + state.directory_revision.bytes,
            directory.model_dump_json().encode(),
        )
        db.execute(
            "INSERT OR REPLACE INTO personal_state VALUES(1,?,?)",
            (str(state.directory_revision), payload),
        )

    def read_personal(self, db: sqlite3.Connection) -> tuple[Directory, set[str]]:
        try:
            state = self.check(db)
            return self._read_directory(db, state), state.managed
        except sqlite3.Error:
            raise Unavailable from None

    @contextmanager
    def personal(
        self,
        db: sqlite3.Connection,
        *,
        remove_person: str | None = None,
        remove_phone: tuple[str, UUID] | None = None,
    ) -> Iterator[tuple[Directory, set[str]]]:
        with db:
            db.execute("BEGIN IMMEDIATE")
            state = self.check(db)
            directory = self._read_directory(db, state)
            prior = directory.model_copy(deep=True)
            managed = set(state.managed)
            # A restored snapshot can omit newer registrations. Invalidate those
            # too, even if a different snapshot is subsequently restored.
            removed = set()
            if remove_phone is not None:
                owner, key = remove_phone
                if state.phones.get(key) != owner:
                    raise Unavailable
                removed.add(key)
            if remove_person is not None:
                removed.update(k for k, v in state.phones.items() if v == remove_person)
                revision = state.profiles.pop(remove_person, None)
                if revision:
                    removed.add(revision)
                directory.profiles.pop(remove_person, None)
            for key in removed:
                directory.phones.pop(key, None)
                state.phones.pop(key, None)
                state.counters.pop(key, None)
            yield directory, managed
            if directory == prior and managed == state.managed and not removed:
                return
            state.managed.update(managed)
            state.phones.update({k: v.person for k, v in directory.phones.items()})
            for key, entry in directory.phones.items():
                if isinstance(entry, Passkey):
                    if entry.counter < state.counters.get(key, 0):
                        raise Unavailable
                    state.counters[key] = entry.counter
            for person, profile in directory.profiles.items():
                previous = state.profiles.get(person)
                if previous and previous != profile.revision:
                    removed.add(previous)
                state.profiles[person] = profile.revision
            state.retired.update(removed)
            state.directory_revision = uuid4()
            self._store_directory(db, state, directory)
            self._save(db, state, self.read_mail(db))

    def _upgrade_legacy(self, db: sqlite3.Connection) -> None:
        """Only for trusted old databases staged wholly in RAM."""
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA secure_delete=ON")
        with closing(storage.workspace()) as work, db:
            storage.initialize(db)
            work.executemany(
                "INSERT INTO memories VALUES(?,?,?,?,?,?)",
                db.execute(
                    "SELECT id,owner,operation,site,scope,current FROM memories"
                ),
            )
            for key, version, payload in db.execute(
                "SELECT id,version,payload FROM revisions ORDER BY rowid"
            ):
                try:
                    m = Memory.model_validate_json(payload)
                except ValueError:
                    raise Unavailable from None
                if (
                    str(m.id) != key
                    or m.version != version
                    or version < 1
                    or not work.execute(
                        "SELECT 1 FROM memories WHERE id=? AND owner=? AND site=? AND scope=? AND current>=?",
                        (key, m.owner, m.site, m.scope, version),
                    ).fetchone()
                ):
                    raise Unavailable
                work.execute(
                    "INSERT INTO revisions VALUES(?,?,?)", (key, version, payload)
                )
            if work.execute(
                "SELECT 1 FROM memories m WHERE current!=(SELECT count(*) FROM revisions WHERE id=m.id)"
            ).fetchone():
                raise Unavailable
            self._store_memories(db, work, _Journal())
            db.execute("DELETE FROM revisions")
            db.execute("DELETE FROM memories")
        db.execute("VACUUM")

    def migrate_memories(self, source: Path, destination: Path) -> None:
        """Offline, explicit legacy import. Never overwrite the original."""
        if (
            source.is_symlink()
            or destination.exists()
            or destination.is_symlink()
            or not self.path.is_file()
        ):
            raise Unavailable
        with closing(sqlite3.connect(":memory:")) as db:
            with closing(
                sqlite3.connect(source.absolute().as_uri() + "?mode=ro", uri=True)
            ) as old:
                old.backup(db)
            db.execute("ATTACH DATABASE ? AS recovery", (str(self.path),))
            state = self.check(db)
            if state.memory_revision is not None or storage.present(db):
                raise Unavailable
            self._read_directory(db, state)
            self.read_mail(db)
            self._upgrade_legacy(db)
            with db:
                self._restore_memories(db, state)
            with closing(storage.workspace()) as work:
                self.load_memories(db, work)
            _publish(destination, db.serialize())

    def backup(self, db: sqlite3.Connection, path: Path) -> None:
        self._read_directory(db, self.check(db))
        self.read_mail(db)
        with closing(storage.workspace()) as work:
            self.load_memories(db, work)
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
            if not storage.present(db):
                self._upgrade_legacy(db)
            with closing(storage.workspace()) as work:
                self._unpack_memories(db, work)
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
                    or not prior.retired <= state.retired
                    or not prior.managed <= state.managed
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
            if not storage.present(db):
                self._upgrade_legacy(db)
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
                self._restore_memories(db, state)
                if state.directory_revision is not None:
                    # The archive is authenticated but may predate any registration.
                    exists = db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='personal_state'"
                    ).fetchone()
                    directory = Directory()
                    if exists:
                        row = db.execute(
                            "SELECT revision FROM personal_state WHERE id=1"
                        ).fetchone()
                        if not row:
                            raise Unavailable
                        archived = state.model_copy(
                            update={"directory_revision": UUID(row[0])}
                        )
                        directory = self._read_directory(db, archived)
                    self._store_directory(db, state, directory)
                mail = Mailbox()
                mail.load(self.read_mail(db))
                mail.filter_restored(state.removed)
                db.execute("UPDATE vault_state SET sequence=?", (state.sequence,))
                self._store_mail(db, mail.dump())
                if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise Unavailable
            _publish(destination, db.serialize())
