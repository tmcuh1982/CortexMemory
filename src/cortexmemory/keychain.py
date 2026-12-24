"""Small macOS Security.framework bridge. No subprocess or plaintext fallback."""

import ctypes as c
import re
import sys
from contextlib import ExitStack
from pathlib import Path
from secrets import compare_digest, token_bytes

from . import Unavailable
from .external import Replica, external_volume
from .vault import Vault


class KeychainError(Unavailable):
    """Expose only the OSStatus, never the query or its contents."""


def _check(status: int) -> None:
    if status != 0:
        raise KeychainError(status)


def _item(account: str, new: bytes | None, *, update: bool = False) -> bytes:
    if sys.platform != "darwin":
        raise Unavailable
    cf = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    sec = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    ptr = c.c_void_p
    cf.CFRelease.argtypes = [ptr]
    cf.CFRelease.restype = None
    cf.CFDictionaryCreateMutable.argtypes = [ptr, c.c_long, ptr, ptr]
    cf.CFDictionaryCreateMutable.restype = ptr
    cf.CFDictionarySetValue.argtypes = [ptr, ptr, ptr]
    cf.CFDictionarySetValue.restype = None
    cf.CFStringCreateWithCString.argtypes = [ptr, c.c_char_p, c.c_uint32]
    cf.CFStringCreateWithCString.restype = ptr
    cf.CFDataCreate.argtypes = [ptr, c.c_char_p, c.c_long]
    cf.CFDataCreate.restype = ptr
    cf.CFDataGetLength.argtypes = [ptr]
    cf.CFDataGetLength.restype = c.c_long
    cf.CFDataGetBytePtr.argtypes = [ptr]
    cf.CFDataGetBytePtr.restype = ptr
    sec.SecItemAdd.argtypes = [ptr, ptr]
    sec.SecItemCopyMatching.argtypes = [ptr, c.POINTER(ptr)]

    with ExitStack() as stack:

        def owned(value: int) -> int:
            if not value:
                raise Unavailable
            stack.callback(cf.CFRelease, value)
            return value

        def dictionary() -> int:
            return owned(
                cf.CFDictionaryCreateMutable(
                    None,
                    0,
                    c.byref(c.c_byte.in_dll(cf, "kCFTypeDictionaryKeyCallBacks")),
                    c.byref(c.c_byte.in_dll(cf, "kCFTypeDictionaryValueCallBacks")),
                )
            )

        query = dictionary()

        def put(name: str, value: int | c.c_void_p) -> None:
            cf.CFDictionarySetValue(query, ptr.in_dll(sec, name), value)

        put("kSecClass", ptr.in_dll(sec, "kSecClassGenericPassword"))
        for attr, text in (
            ("kSecAttrService", "local.cortexmemory.vault.v1"),
            ("kSecAttrAccount", account),
        ):
            put(
                attr,
                owned(cf.CFStringCreateWithCString(None, text.encode(), 0x08000100)),
            )
        put("kSecAttrSynchronizable", ptr.in_dll(cf, "kCFBooleanFalse"))
        if update:
            if not account.startswith("checkpoint.") or new is None:
                raise Unavailable
            sec.SecItemUpdate.argtypes = [ptr, ptr]
            put(
                "kSecUseAuthenticationUI",
                ptr.in_dll(sec, "kSecUseAuthenticationUIFail"),
            )
            changes = dictionary()
            data = owned(cf.CFDataCreate(None, new, len(new)))
            cf.CFDictionarySetValue(changes, ptr.in_dll(sec, "kSecValueData"), data)
            _check(sec.SecItemUpdate(query, changes))
            return new
        if new is not None:
            put("kSecValueData", owned(cf.CFDataCreate(None, new, len(new))))
            _check(sec.SecItemAdd(query, None))
            return new
        put("kSecReturnData", ptr.in_dll(cf, "kCFBooleanTrue"))
        put("kSecUseAuthenticationUI", ptr.in_dll(sec, "kSecUseAuthenticationUIFail"))
        result = ptr()
        _check(sec.SecItemCopyMatching(query, c.byref(result)))
        if not result.value:
            raise Unavailable
        data = owned(result.value)
        if cf.CFDataGetLength(data) != 32:
            raise Unavailable
        return c.string_at(cf.CFDataGetBytePtr(data), 32)


class _MacWitness:
    def __init__(self, account: str, create: bool) -> None:
        self.account = "checkpoint." + account
        self.create = create

    def read(self) -> bytes:
        try:
            return _item(self.account, None)
        except (OSError, ValueError, AttributeError):
            raise Unavailable from None

    def advance(self, previous: bytes | None, latest: bytes) -> None:
        try:
            if previous is None:
                if not self.create:
                    raise Unavailable
                _item(self.account, latest)
                self.create = False
            else:
                if not compare_digest(previous, self.read()):
                    raise Unavailable
                _item(self.account, latest, update=True)
            if not compare_digest(latest, self.read()):
                raise Unavailable
        except (OSError, ValueError, AttributeError):
            raise Unavailable from None


def mac_vault(
    account: str, journal: Path, *, create: bool = False, external: Path | None = None
) -> Vault:
    """Creation is explicit and add-only. Never regenerate a missing key."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", account) or (
        create and journal.exists()
    ):
        raise Unavailable
    replica = None
    if external is not None:
        volume = external_volume(journal.parent, external)
        replica = Replica(external / f"{account}.cmreplica")
        if create and (replica.path.exists() or replica.path.is_symlink()):
            raise Unavailable
        if not create:
            replica.read()
        account = f"external.{volume.hex}.{account}"
    try:
        key = _item(account, token_bytes(32) if create else None)
    except (OSError, ValueError, AttributeError):
        raise Unavailable from None
    return Vault(key, journal, witness=_MacWitness(account, create), replica=replica)
