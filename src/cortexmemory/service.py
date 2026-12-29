"""Single-threaded authority for the offline simulator. Administration stays local."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import compare_digest, token_urlsafe
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from pydantic import Field

from . import (
    Access,
    Conflict,
    Fact,
    Identifier,
    Memory,
    Scope,
    Site,
    Store,
    Unavailable,
    _Model,
)
from .personal import Passkey, Registration, SavedProfile
from .personal import PersonalProfile as PersonalProfile  # noqa: PLC0414 - public re-export
from .simulation import Delivery, Deposit, Event, FakeCalendar, Mailbox

if TYPE_CHECKING:
    from .obsidian import CorrectionReview, Projection

DISCREET = (
    "Je ne partage pas les informations personnelles. Je peux prendre un message."
)


class Device(_Model):
    name: Identifier
    site: Site
    room: Identifier

    @property
    def timezone(self) -> str:
        return {"PL": "Europe/Warsaw", "BE": "Europe/Brussels"}[self.site]


@dataclass(frozen=True, slots=True, repr=False)
class PhoneCredential:
    """Synthetic handset possession factor. Never serialize into server state."""

    id: UUID
    secret: str


@dataclass(frozen=True, repr=False)
class _PersonalGrant:
    person: str
    code: str
    expires: datetime
    # None reads the profile, UUID reads one private memory, profile replaces preferences.
    target: PersonalProfile | UUID | None


class Policy(_Model):
    person: Identifier
    language: Identifier = "fr"
    homes: frozenset[Site] = frozenset()
    readable_homes: frozenset[Site] = Field(
        default_factory=lambda data: data.get("homes", frozenset())
    )
    writable_homes: frozenset[Site] = frozenset()
    common: bool = Field(False, strict=True)
    common_read: bool = Field(
        default_factory=lambda data: data.get("common", False), strict=True
    )
    common_write: bool = Field(False, strict=True)
    correctable_homes: frozenset[Site] = frozenset()
    deletable_homes: frozenset[Site] = frozenset()
    shareable_homes: frozenset[Site] = frozenset()
    common_correct: bool = Field(False, strict=True)
    common_delete: bool = Field(False, strict=True)
    obsidian_homes: frozenset[Site] = frozenset()
    obsidian_shared: frozenset[Site] = frozenset()
    inbox: bool = Field(False, strict=True)
    message_send: frozenset[Site] = frozenset()
    message_receive: frozenset[Site] = frozenset()
    message_receipt: frozenset[Site] = frozenset()
    guest_deposit: frozenset[Site] = frozenset()
    reminder_schedule: frozenset[Site] = frozenset()
    reminder_claim: frozenset[Site] = frozenset()
    recording: bool = Field(False, strict=True)


@dataclass(frozen=True)
class Request:
    device: str
    key: str = field(repr=False)
    token: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class SessionBinding:
    """Host-only snapshot. No credential, pairing state or permissions."""

    device: str
    site: Site
    person: str | None
    expires: datetime


@dataclass(frozen=True)
class _Session:
    token: str = field(repr=False)
    expires: datetime
    person: str | None = None
    pairing: tuple[str, datetime] | None = field(default=None, repr=False)
    approved: str | None = None
    channel: str | None = field(default=None, repr=False)
    registration: UUID | None = field(default=None, repr=False)
    calendar: tuple[str, datetime] | None = field(default=None, repr=False)
    speech: tuple[tuple[UUID, int, int], ...] = ()
    phone: tuple[str, UUID, datetime] | None = field(default=None, repr=False)


def _matches(expected: str, supplied: str) -> bool:
    return (
        isinstance(supplied, str)
        and supplied.isascii()
        and compare_digest(expected, supplied)
    )


class Service:
    """Only memory methods and start/end are intended for the device gateway."""

    def __init__(self, store: Store, *, calendar: FakeCalendar | None = None) -> None:
        self._calendar = calendar
        self._mail = Mailbox()
        self._offline: set[Site] = set()
        self._private: set[str] = set()
        self._store = store
        self._devices: dict[str, tuple[Device, bytes]] = {}
        self._sessions: dict[str, _Session] = {}
        self._policies: dict[str, Policy] = {}
        self._profiles: dict[str, PersonalProfile] = {}
        self._personal_grants: dict[SimulatedPhone, _PersonalGrant] = {}
        self._reminder_epochs: dict[str, int] = {}

    def provision(self, device: Device) -> str:
        """Administrative confirmation, always rotating the device key."""
        self.revoke_device(device.name)
        key = token_urlsafe(32)
        self._devices[device.name] = device, sha256(key.encode()).digest()
        return key

    def _drop(self, *names: str) -> None:
        # Invalidate every channel even if a filesystem cleanup fails.
        for name in names:
            self._sessions.pop(name, None)
        failure = None
        for name in names:
            try:
                self._store._purge_views(device=name)
            except Unavailable as exc:
                failure = exc
        if failure is not None:
            raise failure

    def revoke_device(self, name: str) -> None:
        self._devices.pop(name, None)
        self._drop(name)

    def enroll_phone(
        self, verified_person: str, *, confirmed: bool = False
    ) -> PhoneCredential:
        """Trusted host only, following independent verification and consent."""
        vault = self._store._vault
        policy = self._policies.get(verified_person)
        if not vault or not policy or not policy.recording or confirmed is not True:
            raise Unavailable
        credential = PhoneCredential(uuid4(), token_urlsafe(32))
        with vault.personal(self._store._db) as (directory, managed):
            first = verified_person not in managed
            managed.add(verified_person)
            directory.phones[credential.id] = Registration(
                person=verified_person,
                fingerprint=sha256(credential.secret.encode()).hexdigest(),
            )
        if first:
            # Close previously simulated channels before enforcing registration.
            self.configure(policy)
        return credential

    def enroll_passkey(self, record: Passkey, *, confirmed: bool = False) -> UUID:
        """Trusted adapter only, after verified registration and proof of possession."""
        vault = self._store._vault
        policy = self._policies.get(record.person)
        if not vault or not policy or not policy.recording or confirmed is not True:
            raise Unavailable
        key = uuid4()
        with vault.personal(self._store._db) as (directory, managed):
            if any(
                isinstance(item, Passkey) and item.credential_id == record.credential_id
                for item in directory.phones.values()
            ):
                raise Unavailable
            managed.add(record.person)
            directory.phones[key] = record
        self.configure(policy)
        return key

    def passkey(self, person: str, key: UUID) -> Passkey:
        vault = self._store._vault
        if not vault or person not in self._policies:
            raise Unavailable
        directory, _ = vault.read_personal(self._store._db)
        record = directory.phones.get(key)
        if not isinstance(record, Passkey) or record.person != person:
            raise Unavailable
        return record

    def _accept_assertion(
        self, key: UUID, expected: Passkey, counter: int
    ) -> "SimulatedPhone":
        """Only called by the trusted verifier after checking a fresh signature."""
        vault = self._store._vault
        if (
            not vault
            or expected.person not in self._policies
            or not 0 <= counter <= 4294967295
            or (counter <= expected.counter and (counter or expected.counter))
        ):
            raise Unavailable
        with vault.personal(self._store._db) as (directory, _):
            if directory.phones.get(key) != expected:
                raise Unavailable
            directory.phones[key] = expected.model_copy(update={"counter": counter})
        phone = SimulatedPhone(self, expected.person)
        phone._registration = key
        return phone

    def resume_phone(
        self, verified_person: str, credential: PhoneCredential
    ) -> "SimulatedPhone":
        vault = self._store._vault
        if (
            not vault
            or verified_person not in self._policies
            or not isinstance(credential, PhoneCredential)
            or not isinstance(credential.id, UUID)
        ):
            raise Unavailable
        directory, _ = vault.read_personal(self._store._db)
        record = directory.phones.get(credential.id)
        if (
            not isinstance(record, Registration)
            or record.person != verified_person
            or not isinstance(credential.secret, str)
            or not compare_digest(
                record.fingerprint, sha256(credential.secret.encode()).hexdigest()
            )
        ):
            raise Unavailable
        phone = SimulatedPhone(self, verified_person)
        phone._registration = credential.id
        return phone

    def _check_phone(self, phone: "SimulatedPhone") -> None:
        if (
            phone._service is not self
            or phone._revoked
            or phone._person not in self._policies
        ):
            raise Unavailable
        vault = self._store._vault
        if vault:
            directory, managed = vault.read_personal(self._store._db)
            if phone._registration is None:
                if phone._person in managed:
                    raise Unavailable
            else:
                record = directory.phones.get(phone._registration)
                if not record or record.person != phone._person:
                    raise Unavailable

    def registration_ids(self, verified_person: str) -> tuple[UUID, ...]:
        """Administrative inventory, including registrations missing from an old snapshot."""
        vault = self._store._vault
        if not vault or verified_person not in self._policies:
            raise Unavailable
        state = vault.check(self._store._db)
        return tuple(
            key for key, owner in state.phones.items() if owner == verified_person
        )

    def revoke_registration(self, verified_person: str, registration: UUID) -> None:
        """Administrative removal by opaque ID, even if the handset is lost."""
        vault = self._store._vault
        if not vault or not isinstance(registration, UUID):
            raise Unavailable
        with vault.personal(
            self._store._db, remove_phone=(verified_person, registration)
        ):
            pass
        for phone in tuple(self._personal_grants):
            if phone._registration == registration:
                del self._personal_grants[phone]
        self._drop(
            *(
                name
                for name, session in self._sessions.items()
                if session.registration == registration
            )
        )

    def revoke_phone(self, phone: "SimulatedPhone") -> None:
        """Invalidate only this simulated handset and the channels it paired."""
        if phone._service is not self:
            raise Unavailable
        if phone._registration is not None and not phone._revoked:
            self.revoke_registration(phone._person, phone._registration)
        phone._revoked = True
        self._personal_grants.pop(phone, None)
        attached = [
            name
            for name, session in self._sessions.items()
            if session.channel
            and _matches(session.channel, phone._channels.get(name, ""))
        ]
        phone._channels.clear()
        self._drop(*attached)

    def revoke_person(self, person: str) -> None:
        vault = self._store._vault
        if vault:
            with vault.personal(self._store._db, remove_person=person):
                pass
        self._profiles.pop(person, None)
        self._invalidate(person)
        self._reminder_epochs[person] = self._reminder_epochs.get(person, 0) + 1
        with self._mail.transaction(self._store) as mail:
            mail.revoke(person)

    def _invalidate(self, person: str) -> None:
        self._policies.pop(person, None)
        for phone, grant in tuple(self._personal_grants.items()):
            if grant.person == person:
                del self._personal_grants[phone]
        self._drop(
            *(
                name
                for name, session in self._sessions.items()
                if person in (session.person, session.approved)
            )
        )

    def configure(self, policy: Policy) -> None:
        self._invalidate(policy.person)
        self._policies[policy.person] = policy

    def _profile(self, person: str) -> PersonalProfile:
        policy = self._policies.get(person)
        if not policy:
            raise Unavailable
        vault = self._store._vault
        if vault:
            directory, _ = vault.read_personal(self._store._db)
            profile = directory.profiles.get(person)
            return (
                profile.value if profile else PersonalProfile(language=policy.language)
            )
        return self._profiles.get(person) or PersonalProfile(language=policy.language)

    def authorize_personal(
        self,
        phone: "SimulatedPhone",
        verified_person: str,
        target: PersonalProfile | UUID | None = None,
    ) -> str:
        """Host only, after independent verification. Never expose to a robot."""
        if (
            phone._service is not self
            or phone._revoked
            or phone._person != verified_person
            or verified_person not in self._policies
            or (self._store._vault is not None and phone._registration is None)
            or not isinstance(target, (PersonalProfile, UUID, type(None)))
        ):
            raise Unavailable
        self._check_phone(phone)
        now = datetime.now(UTC)
        self._personal_grants = {
            device: grant
            for device, grant in self._personal_grants.items()
            if now < grant.expires
        }
        code = token_urlsafe(32)
        self._personal_grants[phone] = _PersonalGrant(
            verified_person, code, now + timedelta(seconds=60), target
        )
        return code

    def set_private(self, device: str, enabled: bool) -> None:
        """Trusted local switch. Changing mode ends the current conversation."""
        if device not in self._devices or type(enabled) is not bool:
            raise Unavailable
        self._drop(device)
        if enabled:
            self._private.add(device)
        else:
            self._private.discard(device)

    def disconnect(self, site: Site) -> None:
        """Trusted simulator event. Drop all channels before reconnection."""
        self._offline.add(site)
        self._drop(
            *(
                name
                for name, (device, _) in self._devices.items()
                if device.site == site
            )
        )

    def reconnect(self, site: Site) -> None:
        self._offline.discard(site)

    def _authenticate(self, name: str, key: str) -> Device:
        entry = self._devices.get(name)
        if (
            not entry
            or entry[0].site in self._offline
            or not isinstance(key, str)
            or not compare_digest(entry[1], sha256(key.encode()).digest())
        ):
            raise Unavailable
        return entry[0]

    def start(
        self,
        name: str,
        key: str,
        observed_site: Site,
        *,
        expires_at: datetime | None = None,
    ) -> Request:
        device = self._authenticate(name, key)
        if device.site != observed_site:
            self.revoke_device(name)
            raise Unavailable
        now = datetime.now(UTC)
        expires = now + timedelta(minutes=5)
        if expires_at is not None:
            if expires_at.utcoffset() is None or expires_at <= now:
                raise Unavailable
            expires = min(expires, expires_at.astimezone(UTC))
        return self._issue(device, key, _Session(token_urlsafe(32), expires))

    def session_binding(self, request: Request) -> SessionBinding:
        """Resolve the current binding without extending the original deadline."""
        device, session = self._verify(request)
        return SessionBinding(device.name, device.site, session.person, session.expires)

    def pairing_code(self, public: Request) -> str:
        device, session = self._verify(public)
        if session.person or session.approved or session.pairing:
            raise Unavailable
        code = token_urlsafe(24)
        deadline = min(session.expires, datetime.now(UTC) + timedelta(seconds=60))
        self._sessions[device.name] = replace(session, pairing=(code, deadline))
        return code

    def _pair(
        self, name: str, code: str, person: str, registration: UUID | None
    ) -> str:
        session = self._sessions.get(name)
        if (
            not session
            or not session.pairing
            or session.approved
            or not _matches(session.pairing[0], code)
            or datetime.now(UTC) >= session.pairing[1]
            or person not in self._policies
        ):
            raise Unavailable
        channel = token_urlsafe(32)
        self._sessions[name] = replace(
            session, approved=person, channel=channel, registration=registration
        )
        return channel

    def exchange(self, public: Request) -> Request:
        device, session = self._verify(public)
        if (
            not session.approved
            or session.approved not in self._policies
            or not session.pairing
            or datetime.now(UTC) >= session.pairing[1]
        ):
            raise Unavailable
        return self._issue(
            device,
            public.key,
            _Session(
                token_urlsafe(32),
                session.expires,
                person=session.approved,
                channel=session.channel,
                registration=session.registration,
            ),
        )

    def _issue(self, device: Device, key: str, session: _Session) -> Request:
        self._drop(device.name)
        self._sessions[device.name] = session
        return Request(device.name, key, session.token)

    def _verify(self, request: Request) -> tuple[Device, _Session]:
        device = self._authenticate(request.device, request.key)
        session = self._sessions.get(device.name)
        if not session or not _matches(session.token, request.token):
            raise Unavailable
        if datetime.now(UTC) >= session.expires:
            self._drop(device.name)
            raise Unavailable
        return device, session

    def end(self, request: Request) -> None:
        device, _ = self._verify(request)
        self._drop(device.name)

    def elevate(self, public: Request, verified_person: str) -> Request:
        """Trusted phone adapter only, after independent person verification."""
        device, session = self._verify(public)
        if session.person is not None or verified_person not in self._policies:
            raise Unavailable
        return self._issue(
            device,
            public.key,
            _Session(token_urlsafe(32), session.expires, verified_person),
        )

    def approve_read(self, request: Request, verified_person: str, key: UUID) -> str:
        """Trusted phone adapter only. A new approval supersedes the last one."""
        device, session = self._verify(request)
        return self._approve(device, session, verified_person, key)

    def _approve(
        self, device: Device, session: _Session, verified_person: str, key: UUID
    ) -> str:
        if not session.person or session.person != verified_person:
            raise Unavailable
        code = token_urlsafe(32)
        deadline = min(session.expires, datetime.now(UTC) + timedelta(seconds=60))
        self._sessions[device.name] = replace(session, phone=(code, key, deadline))
        return code

    def phone_read(self, request: Request, code: str, key: UUID) -> Memory:
        """Return the current private revision only to the trusted phone adapter."""
        device, session = self._verify(request)
        return self._read_private(device, session, code, key)

    def _read_private(
        self, device: Device, session: _Session, code: str, key: UUID
    ) -> Memory:
        if not session.phone or not _matches(session.phone[0], code):
            raise Unavailable
        self._sessions[device.name] = replace(session, phone=None)
        _, target, deadline = session.phone
        if key != target or datetime.now(UTC) >= deadline:
            raise Unavailable
        item = self._store.current(self._grant(device, session, private=True), key)
        if self._sessions.get(device.name) != replace(session, phone=None):
            raise Unavailable
        if item.scope != "private" or datetime.now(UTC) >= deadline:
            raise Unavailable
        return item

    def _access(self, request: Request) -> Access:
        return self._grant(*self._verify(request))

    def _grant(
        self, device: Device, session: _Session, *, private: bool = False
    ) -> Access:
        if session.person is None or session.person not in self._policies:
            raise Unavailable
        policy = self._policies[session.person]
        if device.name in self._private:
            policy = policy.model_copy(update={"recording": False})
        return Access(
            device=device.name,
            site=device.site,
            expires=session.expires,
            private_channel=private,
            **(
                {"person": policy.person, "recording": policy.recording}
                if private
                else policy.model_dump(include=set(Access.model_fields))
            ),
        )

    def calendar_reply(self, request: Request) -> str:
        self._verify(request)
        return DISCREET

    def send(self, request: Request, data: Deposit) -> UUID:
        device, session = self._verify(request)
        recipient = self._policies.get(data.recipient)
        if (
            device.name in self._private
            or not data.confirmed
            or not recipient
            or not recipient.inbox
            or data.destination not in recipient.homes
            or data.destination not in recipient.message_receive
            or (
                session.person is None
                and data.destination not in recipient.guest_deposit
            )
        ):
            raise Unavailable
        if session.person:
            sender = self._policies[session.person]
            if (
                not sender.recording
                or device.site not in sender.homes
                or device.site not in sender.message_send
            ):
                raise Unavailable
        with self._mail.transaction(self._store) as mail:
            self._verify(request)
            return mail.send(
                device.name, device.site, session.person, data, datetime.now(UTC)
            )

    def enqueue(self, request: Request, key: UUID) -> None:
        item = self.current(request, key)
        device, session = self._verify(request)
        if len(session.speech) >= 8:
            raise Unavailable
        self._sessions[device.name] = replace(
            session, speech=session.speech + ((key, item.version, 0),)
        )

    def speak(self, request: Request) -> str | None:
        device, session = self._verify(request)
        if not session.speech:
            return None
        (key, version, offset), *rest = session.speech
        # Drop the queue on failure, including a storage outage.
        self._sessions[device.name] = replace(session, speech=())
        item = self.current(request, key)
        if item.version != version:
            raise Unavailable
        text = item.fact.text
        end = offset + 40
        if end < len(text):
            rest.insert(0, (key, version, end))
        _, live = self._verify(request)
        self._sessions[device.name] = replace(live, speech=tuple(rest))
        return text[offset:end]

    def search(
        self,
        request: Request,
        query: str = "",
        *,
        scope: Scope | None = None,
        origin: Site | None = None,
        limit: int = 20,
    ) -> list[Memory]:
        result = self._store.search(
            self._access(request), query, scope=scope, origin=origin, limit=limit
        )
        self._verify(request)
        return result

    def current(self, request: Request, key: UUID) -> Memory:
        result = self._store.current(self._access(request), key)
        self._verify(request)
        return result

    def history(self, request: Request, key: UUID) -> list[Memory]:
        result = self._store.history(self._access(request), key)
        self._verify(request)
        return result

    def create(
        self,
        request: Request,
        fact: Fact,
        operation: UUID,
        *,
        scope: Scope = "private",
        confirmed: bool = False,
    ) -> Memory:
        result = self._store.create(
            self._access(request), fact, operation, scope=scope, confirmed=confirmed
        )
        self._verify(request)
        return result

    def check_share(
        self, request: Request, key: UUID, expected: int, *, confirmed: bool = False
    ) -> None:
        """Trusted host check only, for home to shared."""
        self._store.check_share(
            self._access(request), key, expected, confirmed=confirmed
        )
        self._verify(request)

    def correct(
        self,
        request: Request,
        key: UUID,
        expected: int,
        fact: Fact,
        *,
        confirmed: bool = False,
    ) -> Memory:
        result = self._store.correct(
            self._access(request), key, expected, fact, confirmed=confirmed
        )
        self._verify(request)
        return result

    def forget(
        self, request: Request, key: UUID, expected: int, *, confirmed: bool = False
    ) -> None:
        self._store.forget(self._access(request), key, expected, confirmed=confirmed)


class SimulatedPhone:
    """Trusted local fixture. Never construct from a robot request."""

    def __init__(self, service: Service, verified_person: str) -> None:
        self._service = service
        self._person = verified_person
        self._channels: dict[str, str] = {}
        self._revoked = False
        self._registration: UUID | None = None

    def _consume_personal(self, code: str) -> _PersonalGrant:
        self._service._check_phone(self)
        grant = self._service._personal_grants.get(self)
        if (
            not grant
            or not _matches(grant.code, code)
            or grant.person != self._person
            or grant.person not in self._service._policies
            or datetime.now(UTC) >= grant.expires
        ):
            raise Unavailable
        del self._service._personal_grants[self]
        return grant

    def profile(self, code: str) -> PersonalProfile:
        if self._consume_personal(code).target is not None:
            raise Unavailable
        return self._service._profile(self._person)

    def update_profile(self, code: str, *, confirmed: bool = False) -> PersonalProfile:
        change = self._consume_personal(code).target
        if (
            not isinstance(change, PersonalProfile)
            or confirmed is not True
            or not self._service._policies[self._person].recording
        ):
            raise Unavailable
        current = self._service._profile(self._person)
        if change.version != current.version:
            raise Conflict
        saved = PersonalProfile(
            version=current.version + 1,
            language=change.language,
            preferred_name=change.preferred_name,
        )
        store = self._service._store
        if store._vault:
            with store._vault.personal(store._db) as (directory, _):
                previous = directory.profiles.get(self._person)
                if (previous.value.version if previous else 0) != change.version:
                    raise Conflict
                directory.profiles[self._person] = SavedProfile(
                    revision=uuid4(), value=saved
                )
        else:
            self._service._profiles[self._person] = saved
        return saved

    def personal_memory(self, code: str) -> Memory:
        grant = self._consume_personal(code)
        if not isinstance(grant.target, UUID):
            raise Unavailable
        item = self._service._store._personal_memory(self._person, grant.target)
        if datetime.now(UTC) >= grant.expires:
            raise Unavailable
        return item

    def pair(self, device: str, code: str) -> None:
        self._service._check_phone(self)
        self._channels[device] = self._service._pair(
            device, code, self._person, self._registration
        )

    def _bound(self, device: str) -> tuple[Device, _Session]:
        self._service._check_phone(self)
        session = self._service._sessions.get(device)
        if (
            not session
            or not session.channel
            or session.person != self._person
            or not _matches(session.channel, self._channels.get(device, ""))
            or datetime.now(UTC) >= session.expires
        ):
            raise Unavailable
        return self._service._devices[device][0], session

    def _check_view(self, view: "Projection") -> None:
        if view._service is not self._service:
            raise Unavailable
        self._bound(view.device)
        self._service._verify(view._request)

    def review_correction(
        self, view: "Projection", key: UUID
    ) -> "CorrectionReview | None":
        self._check_view(view)
        review = view._review(key)
        self._check_view(view)
        return review

    def approve_correction(
        self, view: "Projection", review: "CorrectionReview", *, confirmed: bool = False
    ) -> Memory:
        self._check_view(view)
        with view._lock:
            draft = view._consume(review)
            if confirmed is not True:
                raise Unavailable
            self._check_view(view)
            return self._service.correct(
                view._request, draft.id, draft.version, draft.fact, confirmed=True
            )

    def reject_correction(self, view: "Projection", review: "CorrectionReview") -> None:
        self._check_view(view)
        with view._lock:
            draft = view._consume(review)
            self._check_view(view)
            view.discard(draft.id)
            view.sync()

    def create(
        self, device: str, fact: Fact, operation: UUID, *, confirmed: bool = False
    ) -> Memory:
        grant = self._service._grant(*self._bound(device), private=True)
        result = self._service._store.create(
            grant, fact, operation, confirmed=confirmed
        )
        self._bound(device)
        return result

    def approve_read(self, device: str, key: UUID) -> str:
        return self._service._approve(*self._bound(device), self._person, key)

    def read(self, device: str, code: str, key: UUID) -> Memory:
        return self._service._read_private(*self._bound(device), code, key)

    def _calendar_for(self, device: str) -> tuple[_Session, FakeCalendar]:
        _, session = self._bound(device)
        calendar = self._service._calendar
        if not calendar or calendar.owner != self._person:
            raise Unavailable
        return session, calendar

    def approve_calendar(self, device: str) -> str:
        session, _ = self._calendar_for(device)
        code = token_urlsafe(32)
        deadline = min(session.expires, datetime.now(UTC) + timedelta(seconds=60))
        self._service._sessions[device] = replace(session, calendar=(code, deadline))
        return code

    def next_event(self, device: str, code: str) -> Event | None:
        session, calendar = self._calendar_for(device)
        if not session.calendar or not _matches(session.calendar[0], code):
            raise Unavailable
        self._service._sessions[device] = replace(session, calendar=None)
        deadline = session.calendar[1]
        now = datetime.now(UTC)
        if now >= deadline:
            raise Unavailable
        event = calendar.upcoming(now)
        _, live = self._bound(device)
        if live.channel != session.channel or datetime.now(UTC) >= deadline:
            raise Unavailable
        return event

    def _inbox_site(self, device: str, *, receipt: bool = False) -> Site:
        robot, _ = self._bound(device)
        policy = self._service._policies[self._person]
        allowed = policy.message_receipt if receipt else policy.message_receive
        if (
            not policy.inbox
            or robot.site not in policy.homes
            or robot.site not in allowed
        ):
            raise Unavailable
        return robot.site

    def receive(self, device: str) -> Delivery | None:
        site = self._inbox_site(device)
        with self._service._mail.transaction(self._service._store) as mail:
            delivery = mail.receive(self._person, site, datetime.now(UTC))
            self._bound(device)
            return delivery

    def acknowledged(self, device: str, key: UUID) -> bool:
        site = self._inbox_site(device, receipt=True)
        with self._service._mail.transaction(self._service._store) as mail:
            self._bound(device)
            return mail.acknowledged(self._person, site, key, datetime.now(UTC))
