"""Session-scoped Markdown for the trusted host. No Obsidian runtime required."""

import json
import os
import stat
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from threading import RLock, Timer
from typing import Literal, Self
from uuid import UUID

from pydantic import Field

from . import Access, Conflict, Fact, Memory, Unavailable, _Model
from .pilot import Pilot
from .service import Request, Service

_FOLDERS = (
    "Companion",
    "Households",
    "Households/Belgium",
    "Households/Poland",
    "Shared",
    "People",
    "Projects",
    "Decisions",
    "Reminders",
    "Messages",
    "Journal",
    "Archive",
    "Templates",
)
_COUNTRY = {"BE": "Belgium", "PL": "Poland"}


class Proposal(_Model):
    id: UUID
    version: int
    fact: Fact = Field(repr=False)


class CorrectionReview(_Model):
    original: Memory = Field(repr=False)
    proposal: Proposal = Field(repr=False)
    expires: datetime
    nonce: str = Field(repr=False)

    def digest(self) -> bytes:
        return sha256(self.model_dump_json().encode()).digest()


def _literal(value: str) -> str:
    # Each line stays inside an indented code block, including Markdown fences.
    return "\n".join(
        "    " + line
        for line in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    )


def _title(item: Memory) -> str:
    # Never interpolate free text into Markdown headings or wiki links.
    kind = "Memory" if item.fact.kind == "reported" else item.fact.kind.capitalize()
    return f"{kind} · {_COUNTRY[item.site]} · {item.captured:%Y-%m-%d %H:%M:%S} UTC"


def _header(item: Memory, created: str) -> str:
    fields = {
        "id": str(item.id),
        "type": item.fact.kind,
        "scope": item.scope,
        "site": item.site,
        "author": item.owner,
        "created_at": created,
        "updated_at": item.captured.isoformat(),
        "edited_at": item.edited_at,
        "language": "und",
        "status": "confirmed",
        "version": item.version,
    }
    meta = "".join(f"{key}: {json.dumps(value)}\n" for key, value in fields.items())
    return f"---\n{meta}---\n\n# {_title(item)}\n\n[[Index]]\n\n## Source\n\n{_literal(item.fact.source)}\n\n## Memory\n\n"


class Projection:
    """One fresh, host-owned directory per session and scope. Use as a context manager."""

    def __init__(
        self,
        service: Service,
        request: Request,
        root: Path,
        *,
        scope: Literal["home", "shared"],
        pilot: Pilot | None = None,
    ) -> None:
        self._service = service
        self._request = request
        self._scope = scope
        self._pilot = pilot
        self.root = root.absolute()
        self._dirs: dict[str, int] = {}
        self._files: set[tuple[str, str]] = set()
        self._notes: dict[UUID, tuple[str, str, int]] = {}
        self._lock = RLock()
        self._timer: Timer | None = None
        self._pending: tuple[UUID, bytes] | None = None
        self._closed = False

    @property
    def device(self) -> str:
        return self._request.device

    def _access(self) -> Access:
        if self._closed or self._scope not in ("home", "shared"):
            raise Unavailable
        a = self._service._access(self._request)
        if not a.person or not a.recording or a.site not in a.homes:
            raise Unavailable
        policy = self._service._policies[a.person]
        if self._scope == "home":
            if a.site not in policy.obsidian_homes or a.site not in a.readable_homes:
                raise Unavailable
        elif a.site not in policy.obsidian_shared or not a.common or not a.common_read:
            raise Unavailable
        return a

    def _write(self, folder: str, name: str, text: str) -> None:
        fd = os.open(
            name,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
            0o600,
            dir_fd=self._dirs[folder],
        )
        self._files.add((folder, name))
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(text)

    def _remove(self, folder: str, name: str) -> None:
        if (folder, name) not in self._files:
            return
        try:
            os.unlink(name, dir_fd=self._dirs[folder])
        except FileNotFoundError:
            pass
        self._files.discard((folder, name))

    def __enter__(self) -> Self:
        if self._dirs:
            raise Unavailable
        access = self._access()
        if (
            any(
                self.root.is_relative_to(active.root)
                for active in tuple(self._service._store._projections)
            )
            or self.root.parent.resolve() != self.root.parent
            or self.root.parent.stat().st_uid != os.getuid()
            or self.root.parent.stat().st_mode & 0o077
        ):
            raise Unavailable
        self.root.mkdir(mode=0o700)
        try:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            self._dirs[""] = os.open(self.root, flags)
            for path in (*_FOLDERS, ".obsidian"):
                parent, _, name = path.rpartition("/")
                base = self._dirs[parent]
                os.mkdir(name, 0o700, dir_fd=base)
                self._dirs[path] = os.open(name, flags, dir_fd=base)
            self._service._store._projections.add(self)
            # Seed only this new vault. Leave its non-sensitive preferences to Obsidian.
            self._write(
                ".obsidian",
                "app.json",
                json.dumps(
                    {
                        "showInlineTitle": False,
                        "propertiesInDocument": "hidden",
                        "defaultViewMode": "preview",
                    }
                ),
            )
            self._files.remove((".obsidian", "app.json"))
            profile = "# Personality\n"
            if self._pilot:
                if self._pilot._service is not self._service:
                    raise Unavailable
                _, version, identity, _ = self._pilot.identity(self._request)
                profile += (
                    f"\nVersion {version}\n\n"
                    + _literal(identity.model_dump_json(indent=2))
                    + "\n"
                )
            self._write("Companion", "Personality.md", profile)
            self._write("Companion", "Preferences.md", "# Preferences\n")
            self._write(
                "Templates", "Memory.md", "# Memory\n\n## Source\n\n## Memory\n"
            )
            self.sync()
            delay = (access.expires - datetime.now(UTC)).total_seconds()
            if delay <= 0:
                raise Unavailable
            self._timer = Timer(delay, self.close)
            self._timer.daemon = True
            self._timer.start()
            return self
        except BaseException:
            self.close()
            raise

    def sync(self) -> None:
        """Materialize new or invalidated revisions. Preserve edits to existing notes."""
        with self._lock:
            try:
                if not self._dirs:
                    raise Unavailable
                access = self._access()
                store = self._service._store
                rows = store._read(access, scope=self._scope)
                current = {m.id: m.version for m in rows}
                for key, (_, _, version) in list(self._notes.items()):
                    if current.get(key) != version:
                        self.discard(key)
                links = [
                    "# Index",
                    "",
                    "[[Companion/Personality|Personality]]",
                    "",
                    "## Memories",
                    "",
                ]
                for item in rows:
                    self._access()
                    folder = (
                        "Shared"
                        if self._scope == "shared"
                        else "Households/" + _COUNTRY[item.site]
                    )
                    if item.fact.kind == "decision":
                        folder = "Decisions"
                    name = f"Memory-{item.id}.md"
                    if item.id in self._notes:
                        try:
                            info = os.stat(
                                name, dir_fd=self._dirs[folder], follow_symlinks=False
                            )
                        except FileNotFoundError:
                            self.discard(item.id)
                        else:
                            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                                raise Unavailable
                    if item.id not in self._notes:
                        header = self._prefix(item)
                        self._write(
                            folder, name, header + _literal(item.fact.text) + "\n"
                        )
                        self._notes[item.id] = (folder, name, item.version)
                    links.append(f"- [[{folder}/{name[:-3]}|{_title(item)}]]")
                self._remove("", "Index.md")
                self._write("", "Index.md", "\n".join(links) + "\n")
                self._access()
            except BaseException:
                self.close()
                raise

    def _prefix(self, item: Memory) -> str:
        # Only the first timestamp, after SQL has authorized the current revision.
        created = self._service._store._db.execute(
            "SELECT json_extract(payload,'$.captured') FROM revisions WHERE id=? AND version=1",
            (str(item.id),),
        ).fetchone()
        if not created:
            raise Unavailable
        return _header(item, created[0])

    def proposal(self, key: UUID) -> Proposal | None:
        """Only the body can change. No YAML parser, links, tools or commands."""
        with self._lock:
            access = self._access()
            if key not in self._notes:
                raise Unavailable
            folder, name, version = self._notes[key]
            item = self._service.current(self._request, key)
            if item.owner != access.person or item.scope != self._scope:
                raise Unavailable
            if not self._service._store._can_write(access, item.scope) or (
                access.site not in access.correctable_homes
                if item.scope == "home"
                else not access.common_correct
            ):
                raise Unavailable
            if item.version != version:
                raise Conflict
            try:
                fd = os.open(
                    name,
                    os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                    dir_fd=self._dirs[folder],
                )
                with os.fdopen(fd, "rb") as file:
                    info = os.fstat(fd)
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        raise Unavailable
                    raw = file.read(65537)
                text = raw.decode("utf-8")
            except (OSError, ValueError):
                raise Unavailable from None
            prefix = self._prefix(item)
            if len(raw) > 65536 or not text.startswith(prefix):
                raise Unavailable
            lines = text[len(prefix) :].removesuffix("\n").split("\n")
            if any(not line.startswith("    ") for line in lines):
                raise Unavailable
            body = "\n".join(line[4:] for line in lines)
            self._access()
            if _literal(body) == _literal(item.fact.text):
                return None
            try:
                fact = Fact.model_validate(
                    {**item.fact.model_dump(), "text": body, "source": "Obsidian"}
                )
            except ValueError:
                raise Unavailable from None
            return Proposal(id=key, version=version, fact=fact)

    def _review(self, key: UUID) -> CorrectionReview | None:
        with self._lock:
            self._pending = None
            draft = self.proposal(key)
            if draft is None:
                return None
            original = self._service.current(self._request, key)
            if original.version != draft.version:
                raise Conflict
            review = CorrectionReview(
                original=original,
                proposal=draft,
                expires=min(
                    self._access().expires, datetime.now(UTC) + timedelta(seconds=60)
                ),
                nonce=token_urlsafe(32),
            )
            self._pending = (key, review.digest())
            return review

    def _consume(self, review: CorrectionReview) -> Proposal:
        # Called under the projection lock by the paired phone only.
        pending, self._pending = self._pending, None
        if (
            pending is None
            or pending != (review.proposal.id, review.digest())
            or datetime.now(UTC) >= review.expires
        ):
            raise Unavailable
        draft = self.proposal(pending[0])
        if (
            draft is None
            or draft != review.proposal
            or datetime.now(UTC) >= review.expires
        ):
            raise Unavailable
        return draft

    def discard(self, key: UUID) -> None:
        with self._lock:
            if self._pending and self._pending[0] == key:
                self._pending = None
            if key in self._notes:
                folder, name, _ = self._notes[key]
                self._remove(folder, name)
                self._remove("", "Index.md")
                del self._notes[key]

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._pending = None
            if self._timer:
                self._timer.cancel()
            self._service._store._projections.discard(self)
            errors = []
            for folder, name in tuple(self._files):
                try:
                    self._remove(folder, name)
                except OSError as exc:
                    errors.append(exc)
            for fd in self._dirs.values():
                os.close(fd)
            self._dirs.clear()
            self._notes.clear()
            if errors:
                raise errors[0]

    def __exit__(self, *args: object) -> None:
        self.close()
