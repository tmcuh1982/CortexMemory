"""Private preferences and handset registrations. No session material."""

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


class Passkey(_Model):
    person: Identifier
    origin: str
    peer_hash: str = Field(pattern=r"^[a-f0-9]{64}$", repr=False)
    credential_id: str = Field(min_length=2, repr=False)
    public_key: str = Field(min_length=2, repr=False)
    handle: str = Field(min_length=64, max_length=64, repr=False)
    counter: int = Field(ge=0, le=4294967295, strict=True)


class SavedProfile(_Model):
    revision: UUID
    value: PersonalProfile = Field(repr=False)


class Directory(_Model):
    profiles: dict[str, SavedProfile] = Field(default_factory=dict, repr=False)
    phones: dict[UUID, Registration | Passkey] = Field(default_factory=dict, repr=False)

    def filter_restored(self, retired: set[UUID]) -> None:
        for person, profile in tuple(self.profiles.items()):
            if profile.revision in retired:
                del self.profiles[person]
        for key in retired:
            self.phones.pop(key, None)
