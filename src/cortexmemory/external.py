"""External disk checks and synchronous, single-writer journal replica."""

import os
import plistlib
import subprocess
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest
from tempfile import NamedTemporaryFile
from uuid import UUID

from . import Unavailable


def _diskutil(*args: str) -> dict[str, object]:
    try:
        proc = subprocess.run(
            ["/usr/sbin/diskutil", *args], capture_output=True, check=True, timeout=10
        )
        value = plistlib.loads(proc.stdout)
        if not isinstance(value, dict):
            raise Unavailable
        return value
    except (
        OSError,
        ValueError,
        plistlib.InvalidFileException,
        subprocess.SubprocessError,
    ):
        raise Unavailable from None


def external_volume(home: Path, folder: Path) -> UUID:
    """Accept only a mounted, writable disk backed by external physical media."""
    path = folder.absolute()
    if (
        path.resolve() != path
        or not path.is_dir()
        or home.stat().st_dev == path.stat().st_dev
    ):
        raise Unavailable
    mount = path
    while mount.parent != mount and mount.parent.stat().st_dev == mount.stat().st_dev:
        mount = mount.parent
    info = _diskutil("info", "-plist", str(mount))
    if (
        info.get("MountPoint") != str(mount)
        or info.get("Internal") is not False
        or info.get("WritableVolume") is not True
    ):
        raise Unavailable
    external = _diskutil("list", "-plist", "external", "physical").get("AllDisks")
    if not isinstance(external, list):
        raise Unavailable
    stores = info.get("APFSPhysicalStores")
    if stores is None:
        backing = [info.get("DeviceIdentifier")]
    elif isinstance(stores, list) and all(isinstance(s, dict) for s in stores):
        backing = [s.get("APFSPhysicalStore") for s in stores]
    else:
        raise Unavailable
    if not backing or any(not isinstance(d, str) or d not in external for d in backing):
        raise Unavailable
    try:
        return UUID(str(info["VolumeUUID"]))
    except (KeyError, ValueError):
        raise Unavailable from None


class Replica:
    """Only ciphertext is copied. Its digest is also anchored in the Keychain."""

    def __init__(self, path: Path) -> None:
        self.path = path.absolute()
        self._device = self.path.parent.stat().st_dev

    def _check(self) -> None:
        parent = self.path.parent
        stat = parent.stat()
        if (
            parent.resolve() != parent
            or stat.st_dev != self._device
            or stat.st_uid != os.getuid()
            or stat.st_mode & 0o077
            or self.path.is_symlink()
        ):
            raise Unavailable

    def read(self) -> bytes:
        try:
            self._check()
            if not self.path.is_file() or self.path.stat().st_mode & 0o077:
                raise Unavailable
            return self.path.read_bytes()
        except OSError:
            raise Unavailable from None

    def advance(self, previous: bytes | None, payload: bytes) -> None:
        try:
            self._check()
            with NamedTemporaryFile(dir=self.path.parent, delete=False) as tmp:
                stage = Path(tmp.name)
                try:
                    tmp.write(payload)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                    self._check()
                    if previous is None:
                        os.link(stage, self.path)
                    elif compare_digest(previous, sha256(self.read()).digest()):
                        os.replace(stage, self.path)
                    else:
                        raise Unavailable
                finally:
                    stage.unlink(missing_ok=True)
            directory = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            if not compare_digest(self.read(), payload):
                raise Unavailable
        except OSError:
            raise Unavailable from None
