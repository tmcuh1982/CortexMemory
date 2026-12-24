"""Freshness checks outside the database and its recovery journal."""

import os
from pathlib import Path
from secrets import compare_digest
from tempfile import NamedTemporaryFile
from typing import Protocol

from . import Unavailable


class Witness(Protocol):
    def read(self) -> bytes: ...
    def advance(self, previous: bytes | None, latest: bytes) -> None: ...


class FileWitness:
    """Single-writer simulation. Protect this path separately from both SQLite files."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> bytes:
        try:
            if self.path.is_symlink() or not self.path.is_file():
                raise Unavailable
            data = self.path.read_bytes()
            if len(data) != 32:
                raise Unavailable
            return data
        except OSError:
            raise Unavailable from None

    def advance(self, previous: bytes | None, latest: bytes) -> None:
        try:
            with NamedTemporaryFile(dir=self.path.parent, delete=False) as temp:
                staged = Path(temp.name)
                try:
                    temp.write(latest)
                    temp.flush()
                    os.fsync(temp.fileno())
                    if previous is None:
                        os.link(staged, self.path)
                    elif compare_digest(self.read(), previous):
                        os.replace(staged, self.path)
                    else:
                        raise Unavailable
                finally:
                    staged.unlink(missing_ok=True)
        except OSError:
            raise Unavailable from None
