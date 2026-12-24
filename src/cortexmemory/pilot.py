"""Offline acceptance fixtures. Only the trusted host controls the pilot."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from . import Identifier, Site, Unavailable, _Model
from .service import Device, Request, Service, SimulatedPhone


class Profile(_Model):
    name: Identifier
    voice: Identifier
    tone: Identifier
    vocabulary: tuple[str, ...] = ()
    gestures: tuple[Identifier, ...] = ()
    rules: tuple[str, ...] = ()


class Pilot:
    """Versioned synthetic companion. No external model or transport."""

    def __init__(self, service: Service, initial: Profile) -> None:
        self._service = service
        self._versions = [initial]
        self._active = 1
        self._reminders: dict[UUID, tuple[str, Site, datetime, int]] = {}

    def publish(self, profile: Profile) -> int:
        self._versions.append(profile)
        self._active = len(self._versions)
        return self._active

    def select(self, version: int) -> None:
        if not 1 <= version <= len(self._versions):
            raise Unavailable
        self._active = version

    def identity(self, request: Request) -> tuple[Site, int, Profile, str]:
        device, session = self._service._verify(request)
        language = "fr"
        if session.person:
            language = self._service._policies[session.person].language
        return device.site, self._active, self._versions[self._active - 1], language

    def dialogue(self, request: Request, local: Callable[[], str]) -> str:
        self._service._verify(request)
        try:
            answer = local()
        except (OSError, Unavailable):
            answer = "Le dialogue local est indisponible."
        self._service._verify(request)
        return answer

    def _recipient(self, phone: SimulatedPhone, name: str) -> tuple[Device, str]:
        if phone._service is not self._service:
            raise Unavailable
        device, session = phone._bound(name)
        if (
            not session.person
            or device.site not in self._service._policies[session.person].homes
        ):
            raise Unavailable
        return device, session.person

    def schedule(self, phone: SimulatedPhone, name: str, local: datetime) -> UUID:
        device, person = self._recipient(phone, name)
        if (
            name in self._service._private
            or not self._service._policies[person].recording
            or device.site not in self._service._policies[person].reminder_schedule
        ):
            raise Unavailable
        zone = ZoneInfo(device.timezone)
        if local.tzinfo != zone:
            raise Unavailable
        instant = local.astimezone(UTC)
        if instant.astimezone(zone).replace(tzinfo=None) != local.replace(tzinfo=None):
            raise Unavailable
        key = uuid4()
        self._reminders[key] = (
            person,
            device.site,
            instant,
            self._service._reminder_epochs.get(person, 0),
        )
        return key

    def claim(self, phone: SimulatedPhone, name: str, key: UUID, now: datetime) -> bool:
        device, person = self._recipient(phone, name)
        if device.site not in self._service._policies[person].reminder_claim:
            raise Unavailable
        row = self._reminders.get(key)
        if (
            not row
            or row[3] != self._service._reminder_epochs.get(person, 0)
            or row[:2] != (person, device.site)
            or now.utcoffset() is None
        ):
            raise Unavailable
        if now.astimezone(UTC) < row[2]:
            return False
        del self._reminders[key]
        return True
