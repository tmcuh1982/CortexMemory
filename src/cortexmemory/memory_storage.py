"""Authenticated SQLite images for small, single-writer memory stores."""

import sqlite3
from secrets import token_bytes
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import Unavailable

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories(
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, operation TEXT NOT NULL,
  site TEXT NOT NULL, scope TEXT NOT NULL, current INTEGER NOT NULL,
  UNIQUE(owner,operation));
CREATE TABLE IF NOT EXISTS revisions(
  id TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL,
  PRIMARY KEY(id,version));
"""

# The simulator can reopen a path in this process only. No fallback key on disk.
_simulator = AESGCM(AESGCM.generate_key(bit_length=256))


def workspace() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA secure_delete=ON")
    db.executescript(SCHEMA)
    return db


def unpack(work: sqlite3.Connection, data: bytes) -> None:
    try:
        work.deserialize(data)
        work.execute("PRAGMA secure_delete=ON")
        work.execute("SELECT id FROM memories LIMIT 1")
        work.execute("SELECT version FROM revisions LIMIT 1")
    except sqlite3.Error:
        raise Unavailable from None


def present(db: sqlite3.Connection) -> bool:
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='memory_state'"
        ).fetchone()
        is not None
    )


def initialize(db: sqlite3.Connection) -> None:
    db.execute(
        "CREATE TABLE memory_state(id INTEGER PRIMARY KEY CHECK(id=1), revision TEXT NOT NULL, payload BLOB NOT NULL)"
    )


def put(db: sqlite3.Connection, revision: UUID, payload: bytes) -> None:
    db.execute(
        "INSERT OR REPLACE INTO memory_state VALUES(1,?,?)", (str(revision), payload)
    )


def get(db: sqlite3.Connection) -> tuple[UUID, bytes]:
    try:
        # Legacy tables are kept empty for inspection and compatibility.
        if db.execute(
            "SELECT 1 FROM memories UNION ALL SELECT 1 FROM revisions LIMIT 1"
        ).fetchone():
            raise Unavailable
        row = db.execute(
            "SELECT revision,payload FROM memory_state WHERE id=1"
        ).fetchone()
        if not row or not isinstance(row[0], str) or not isinstance(row[1], bytes):
            raise Unavailable
        return UUID(row[0]), row[1]
    except (ValueError, sqlite3.Error):
        raise Unavailable from None


def simulate(
    db: sqlite3.Connection, work: sqlite3.Connection, *, save: bool = False
) -> None:
    label = (
        b"simulation/"
        + db.execute("PRAGMA database_list").fetchone()[2].encode()
        + b"/"
    )
    if save:
        revision = uuid4()
        nonce = token_bytes(12)
        put(
            db,
            revision,
            nonce + _simulator.encrypt(nonce, work.serialize(), label + revision.bytes),
        )
        return
    revision, payload = get(db)
    try:
        unpack(
            work,
            _simulator.decrypt(payload[:12], payload[12:], label + revision.bytes),
        )
    except (InvalidTag, ValueError):
        raise Unavailable from None
