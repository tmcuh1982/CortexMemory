"""Private preferences and simulated handset registrations. No session material."""

from uuid import UUID

from pydantic import Field

from . import Identifier, _Model


class PersonalProfile(_Model):
    """Version zero is the default supplied by the trusted policy."""

    version: int = Field(default=0, ge=0, strict=True)
    language: Identifier
    preferred_name: str | None = Field(
        default=None, min_length=1, max_length=80, repr=False
    )


class Registration(_Model):
    person: Identifier
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$", repr=False)


class SavedProfile(_Model):
    revision: UUID
    value: PersonalProfile = Field(repr=False)


class Directory(_Model):
    profiles: dict[str, SavedProfile] = Field(default_factory=dict, repr=False)
    phones: dict[UUID, Registration] = Field(default_factory=dict, repr=False)

    def filter_restored(self, retired: set[UUID]) -> None:
        for person, profile in tuple(self.profiles.items()):
            if profile.revision in retired:
                del self.profiles[person]
        for key in retired:
            self.phones.pop(key, None)
