"""Local shared memory. Only the trusted host may issue Access contexts."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal, Self
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

if TYPE_CHECKING:
    from .obsidian import Projection
    from .vault import Vault

Site = Literal["PL", "BE"]
Scope = Literal["private", "home", "shared"]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]


class Conflict(Exception):
    """Stale revision or operation already applied with different data."""


class Unavailable(Exception):
    """Absent, forgotten or inaccessible memory."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)


class Access(_Model):
    """Trusted grant for one authenticated device and person."""

    device: Identifier
    site: Site
    person: Identifier | None = None
    homes: frozenset[Site] = frozenset()
    readable_homes: frozenset[Site] = Field(
        default_factory=lambda data: data.get("homes", frozenset())
    )
    writable_homes: frozenset[Site] = frozenset()
    common_write: bool = Field(False, strict=True)
    correctable_homes: frozenset[Site] = frozenset()
    deletable_homes: frozenset[Site] = frozenset()
    shareable_homes: frozenset[Site] = frozenset()
    common_correct: bool = Field(False, strict=True)
    common_delete: bool = Field(False, strict=True)
    common: bool = Field(False, strict=True)
    common_read: bool = Field(
        default_factory=lambda data: data.get("common", False), strict=True
    )
    private_channel: bool = Field(False, strict=True)
    recording: bool = Field(False, strict=True)
    expires: AwareDatetime


class Fact(_Model):
    """User-confirmed deposit with evidence and optional event time."""

    text: str = Field(min_length=1, max_length=4000)
    source: str = Field(min_length=1, max_length=256)
    kind: Literal["reported", "observation", "hypothesis", "decision"] = "reported"
    occurred: AwareDatetime | None = None


class Memory(_Model):
    """Immutable revision. Site denotes original capture, not present location."""

    id: UUID
    owner: Identifier
    site: Site
    scope: Scope
    version: int
    device: Identifier
    edited_at: Site
    captured: AwareDatetime
    fact: Fact


class Store:
    """Encrypted local store. Without Vault, only this process can reopen it."""

    def __init__(self, path: Path, *, vault: "Vault | None" = None) -> None:
        from . import memory_storage

        self._vault = vault
        self._projections: set[Projection] = set()
        fresh = not path.exists() or path.stat().st_size == 0
        if not path.exists():
            path.touch(mode=0o600)
        self._db = sqlite3.connect(path)
        self._work = memory_storage.workspace()
        try:
            self._db.execute("PRAGMA secure_delete=ON")
            if fresh:
                self._db.executescript(memory_storage.SCHEMA)
                self._db.execute(
                    "CREATE TABLE vault_state(id INTEGER PRIMARY KEY, lineage BLOB NOT NULL, mail BLOB, sequence INTEGER NOT NULL)"
                )
                memory_storage.initialize(self._db)
            if vault:
                vault.bind(self._db)
            elif self._db.execute("SELECT 1 FROM vault_state").fetchone():
                raise Unavailable
            elif fresh:
                with self._db:
                    memory_storage.simulate(self._db, self._work, save=True)
            self._load()
        except Exception:
            self.close()
            raise

    def _load(self) -> None:
        from . import memory_storage

        if self._vault:
            self._vault.load_memories(self._db, self._work)
        else:
            memory_storage.simulate(self._db, self._work)

    def _persist(self, forgotten: UUID | None = None) -> None:
        from . import memory_storage

        if self._vault:
            self._vault.save_memories(self._db, self._work, forgotten)
        else:
            memory_storage.simulate(self._db, self._work, save=True)

    def backup(self, path: Path) -> None:
        if not self._vault:
            raise Unavailable
        self._vault.backup(self._db, path)

    def close(self) -> None:
        """Release SQLite resources."""
        try:
            self._purge_views()
        finally:
            self._work.close()
            self._db.close()

    def _purge_views(
        self, *, device: str | None = None, key: UUID | None = None
    ) -> None:
        errors = []
        for view in tuple(self._projections):
            if device is not None and device != view.device:
                continue
            try:
                if key is None:
                    view.close()
                else:
                    view.discard(key)
            except OSError as exc:
                errors.append(exc)
        if errors:
            raise Unavailable from errors[0]

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    @staticmethod
    def _rights(a: Access) -> tuple[str, int, int, str]:
        if not a.person or a.expires <= datetime.now(UTC):
            raise Unavailable
        return (
            a.person,
            int(a.private_channel),
            int(a.common and a.common_read and a.site in a.homes),
            a.site if a.site in a.homes and a.site in a.readable_homes else "",
        )

    @staticmethod
    def _can_write(a: Access, scope: Scope) -> bool:
        if scope == "private":
            return a.private_channel
        if a.site not in a.homes:
            return False
        return (scope == "home" and a.site in a.writable_homes) or (
            scope == "shared" and a.common and a.common_write
        )

    def _read(
        self,
        a: Access,
        key: UUID | None = None,
        history: bool = False,
        *,
        scope: Scope | None = None,
        origin: Site | None = None,
    ) -> list[Memory]:
        rights = self._rights(a)
        self._load()
        rows = self._work.execute(
            """
        SELECT r.payload FROM memories m JOIN revisions r ON r.id=m.id
        WHERE m.current>0 AND (? OR r.version=m.current)
        AND (? IS NULL OR m.id=?)
        AND (? IS NULL OR m.scope=?)
        AND (? IS NULL OR m.site=?)
        AND ((m.owner=? AND ? AND m.scope='private')
          OR (? AND m.scope='shared')
          OR (m.site=? AND m.scope='home'))
        ORDER BY r.rowid DESC
        """,
            (
                history,
                None if key is None else str(key),
                str(key),
                scope,
                scope,
                origin,
                origin,
                *rights,
            ),
        )
        return [Memory.model_validate_json(row[0]) for row in rows]

    def search(
        self,
        a: Access,
        query: str = "",
        *,
        scope: Scope | None = None,
        origin: Site | None = None,
        limit: int = 20,
    ) -> list[Memory]:
        """Match literal text after access filtering, newest revisions first."""
        if not 1 <= limit <= 100 or len(query) > 256:
            raise ValueError("Invalid search bounds")
        if not a.person or a.expires <= datetime.now(UTC):
            return []
        return [
            m
            for m in self._read(a, scope=scope, origin=origin)
            if query.casefold() in m.fact.text.casefold()
        ][:limit]

    def _personal_memory(self, person: str, key: UUID) -> Memory:
        """Trusted phone only. No robot site or household grant is needed."""
        self._load()
        row = self._work.execute(
            """
            SELECT r.payload FROM memories m JOIN revisions r
              ON r.id=m.id AND r.version=m.current
            WHERE m.id=? AND m.current>0 AND m.scope='private' AND m.owner=?
            """,
            (str(key), person),
        ).fetchone()
        if row is None:
            raise Unavailable
        item = Memory.model_validate_json(row[0])
        if item.id != key or item.scope != "private" or item.owner != person:
            raise Unavailable
        return item

    def current(self, a: Access, key: UUID) -> Memory:
        """Fetch only one visible current revision."""
        if not isinstance(key, UUID):
            raise Unavailable
        rows = self._read(a, key)
        if not rows:
            raise Unavailable
        return rows[0]

    def history(self, a: Access, key: UUID) -> list[Memory]:
        """Return authorized versions, latest first."""
        if not isinstance(key, UUID):
            raise Unavailable
        rows = self._read(a, key, True)
        if not rows:
            raise Unavailable
        return rows

    def _save(self, m: Memory) -> Memory:
        self._work.execute(
            "INSERT INTO revisions VALUES(?,?,?)",
            (str(m.id), m.version, m.model_dump_json()),
        )
        self._persist()
        return m

    def create(
        self,
        a: Access,
        fact: Fact,
        operation: UUID,
        *,
        scope: Scope = "private",
        confirmed: bool = False,
    ) -> Memory:
        """Record one confirmed operation, never resurrect a forgotten one."""
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            owner = self._rights(a)[0]
            self._load()
            if not (a.recording and confirmed is True and self._can_write(a, scope)):
                raise Unavailable
            row = self._work.execute(
                "SELECT id FROM memories WHERE owner=? AND operation=?",
                (owner, str(operation)),
            ).fetchone()
            if row:
                versions = self.history(a, UUID(row[0]))
                first = versions[-1]
                if (first.scope, first.fact, first.site, first.device) != (
                    scope,
                    fact,
                    a.site,
                    a.device,
                ):
                    raise Conflict
                return versions[0]
            m = Memory(
                id=uuid4(),
                owner=owner,
                site=a.site,
                scope=scope,
                version=1,
                device=a.device,
                edited_at=a.site,
                captured=datetime.now(UTC),
                fact=fact,
            )
            self._work.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,1)",
                (str(m.id), owner, str(operation), a.site, scope),
            )
            return self._save(m)

    def check_share(
        self, a: Access, key: UUID, expected: int, *, confirmed: bool = False
    ) -> None:
        """Check one home revision for sharing to shared. No copy or durable permit."""
        if (
            confirmed is not True
            or type(expected) is not int
            or not a.recording
            or a.site not in a.shareable_homes
            or not self._can_write(a, "shared")
        ):
            raise Unavailable
        item = self.current(a, key)
        if item.scope != "home" or item.owner != a.person:
            raise Unavailable
        if item.version != expected:
            raise Conflict

    def _lock(
        self,
        a: Access,
        key: UUID,
        expected: int,
        confirmed: bool,
        action: Literal["correct", "delete"],
    ) -> Memory:
        self._db.execute("BEGIN IMMEDIATE")
        m = self.current(a, key)
        if (
            m.owner != a.person
            or type(expected) is not int
            or confirmed is not True
            or (
                m.scope == "home"
                and a.site
                not in (
                    a.correctable_homes if action == "correct" else a.deletable_homes
                )
            )
            or (
                m.scope == "shared"
                and not (a.common_correct if action == "correct" else a.common_delete)
            )
            or not self._can_write(a, m.scope)
        ):
            raise Unavailable
        if m.version != expected:
            raise Conflict
        return m

    def correct(
        self,
        a: Access,
        key: UUID,
        expected: int,
        fact: Fact,
        *,
        confirmed: bool = False,
    ) -> Memory:
        """Replace an owned fact with version checking and immutable scope."""
        with self._db:
            if not a.recording:
                raise Unavailable
            m = self._lock(a, key, expected, confirmed, "correct")
            self._purge_views(key=key)
            self._work.execute(
                "UPDATE memories SET current=current+1 WHERE id=?", (str(key),)
            )
            return self._save(
                m.model_copy(
                    update={
                        "version": m.version + 1,
                        "device": a.device,
                        "edited_at": a.site,
                        "captured": datetime.now(UTC),
                        "fact": fact,
                    }
                )
            )

    def forget(
        self, a: Access, key: UUID, expected: int, *, confirmed: bool = False
    ) -> None:
        """Purge all revisions, retaining the operation marker."""
        with self._db:
            self._lock(a, key, expected, confirmed, "delete")
            self._purge_views(key=key)
            self._work.execute("DELETE FROM revisions WHERE id=?", (str(key),))
            self._work.execute("UPDATE memories SET current=0 WHERE id=?", (str(key),))
            self._persist(key)
