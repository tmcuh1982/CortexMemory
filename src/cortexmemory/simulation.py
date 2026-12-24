"""Synthetic calendar and single-worker message delivery."""

import hmac
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from secrets import token_bytes
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field

from . import Conflict, Identifier, Site, Store, Unavailable, _Model


class Event(_Model):
    starts: AwareDatetime
    title: str = Field(min_length=1, max_length=200, repr=False)


@dataclass
class FakeCalendar:
    owner: str
    events: tuple[Event, ...] = field(default=(), repr=False)
    calls: int = field(default=0, init=False)

    def upcoming(self, now: datetime) -> Event | None:
        self.calls += 1
        return min(
            (e for e in self.events if e.starts >= now),
            key=lambda e: e.starts,
            default=None,
        )


class Deposit(_Model):
    operation: UUID
    recipient: Identifier
    destination: Site
    text: str = Field(min_length=1, max_length=500, repr=False)
    confirmed: bool = Field(False, strict=True)


@dataclass(frozen=True)
class Delivery:
    id: UUID
    origin: Site
    sender: str | None
    text: str = field(repr=False)
    received: datetime


@dataclass
class _Envelope:
    id: UUID
    origin: Site
    created: datetime
    deposit: Deposit | None
    recipient: str
    destination: Site
    fingerprint: str = field(repr=False)
    received: datetime | None = None


class _Snapshot(BaseModel):
    secret: str
    items: list[tuple[str, str | None, UUID, _Envelope]]


class Mailbox:
    def __init__(self) -> None:
        self._secret = token_bytes(32)
        self._blocked: set[UUID] = set()
        self._items: dict[tuple[str, str | None, UUID], _Envelope] = {}

    def dump(self) -> bytes:
        return (
            _Snapshot(
                secret=self._secret.hex(),
                items=[(*key, item) for key, item in self._items.items()],
            )
            .model_dump_json()
            .encode()
        )

    def load(self, data: bytes | None) -> None:
        self._items.clear()
        if data is not None:
            snapshot = _Snapshot.model_validate_json(data)
            self._secret = bytes.fromhex(snapshot.secret)
            self._items = {
                (device, sender, op): item
                for device, sender, op, item in snapshot.items
            }

    def filter_restored(self, removed: set[UUID]) -> None:
        for key, item in list(self._items.items()):
            if item.id in removed:
                del self._items[key]
        self.purge(datetime.now(UTC))

    @contextmanager
    def transaction(self, store: Store) -> Iterator["Mailbox"]:
        vault = store._vault
        if not vault:
            yield self
            return
        with store._db as db:
            db.execute("BEGIN IMMEDIATE")
            self._blocked = vault.check(db).removed
            before = vault.read_mail(db)
            self.load(before)
            try:
                pending = {item.id for item in self._items.values() if item.deposit}
                yield self
                after = self.dump()
                if after != before:
                    remaining = {
                        item.id for item in self._items.values() if item.deposit
                    }
                    vault.write_mail(db, after, pending - remaining)
            finally:
                self._items.clear()
                self._blocked = set()

    def purge(self, now: datetime) -> None:
        for key, item in list(self._items.items()):
            if now >= item.created + timedelta(days=30) or (
                item.received and now >= item.received + timedelta(days=7)
            ):
                del self._items[key]

    def revoke(self, person: str) -> None:
        for key, item in list(self._items.items()):
            if item.recipient == person or key[1] == person:
                del self._items[key]

    def send(
        self,
        device: str,
        origin: Site,
        sender: str | None,
        data: Deposit,
        now: datetime,
    ) -> UUID:
        self.purge(now)
        key = device, sender, data.operation
        fingerprint = hmac.digest(
            self._secret, data.model_dump_json().encode(), "sha256"
        )
        fingerprint_hex = fingerprint.hex()
        previous = self._items.get(key)
        if previous:
            if not hmac.compare_digest(previous.fingerprint, fingerprint_hex):
                raise Conflict
            return previous.id
        if sender is None and (
            len(data.text) > 160
            or any(
                k[:2] == (device, None) and now < item.created + timedelta(minutes=5)
                for k, item in self._items.items()
            )
        ):
            raise Unavailable
        identity = f"{device}:{sender or ''}:{data.operation}".encode()
        message_id = UUID(
            bytes=hmac.digest(self._secret, b"id/" + identity, "sha256")[:16]
        )
        if message_id in self._blocked:
            raise Unavailable
        item = _Envelope(
            message_id,
            origin,
            now,
            data,
            data.recipient,
            data.destination,
            fingerprint_hex,
        )
        self._items[key] = item
        return item.id

    def receive(self, person: str, site: Site, now: datetime) -> Delivery | None:
        self.purge(now)
        for (_, sender, _), item in self._items.items():
            if item.recipient == person and item.destination == site and item.deposit:
                delivery = Delivery(
                    item.id, item.origin, sender, item.deposit.text, now
                )
                item.deposit = None
                item.received = now
                return delivery
        return None

    def acknowledged(self, person: str, site: Site, key: UUID, now: datetime) -> bool:
        self.purge(now)
        return any(
            item.id == key
            and item.recipient == person
            and item.destination == site
            and item.received is not None
            for item in self._items.values()
        )
