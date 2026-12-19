"""Rules over a directory user entry: plain Python, no Django and no network.

- ``account_state(attrs, now)``: an Active Directory account's state from ``userAccountControl``,
  ``msDS-User-Account-Control-Computed`` and ``accountExpires``: "" (all well), "disabled", "expired", "locked",
  "password_expired", or "unreadable" (one of them missing or not a number: never taken as "all is well").
- ``object_id(attrs)``: which directory object the entry is (Active Directory's objectGUID, else entryUUID), as
  lower-case hex; ``display_id`` shows it as the directory does.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Final

ACCOUNTDISABLE: Final = 0x2  # userAccountControl
LOCKOUT: Final = 0x10  # msDS-User-Account-Control-Computed
PASSWORD_EXPIRED: Final = 0x800000  # msDS-User-Account-Control-Computed
NEVER: Final = (0, 0x7FFFFFFFFFFFFFFF)  # accountExpires
FILETIME_EPOCH: Final = dt.datetime(1601, 1, 1, tzinfo=dt.UTC)
STATE_ATTRIBUTES: Final = ("userAccountControl", "msDS-User-Account-Control-Computed", "accountExpires")
ID_ATTRIBUTES: Final = ("objectGUID", "entryUUID")  # entryUUID is operational: sent only when asked for
GUID_BYTES: Final = 16


def lowered(attrs: Any) -> dict[str, list]:
    """An entry's attributes with lower-case names, each a list of values."""
    found = {}
    for name, values in (attrs or {}).items():
        found[str(name).lower()] = list(values) if isinstance(values, list | tuple) else [values]
    return found


def text(value: Any) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes | bytearray) else str(value)


def first_text(attrs: dict[str, list], name: str) -> str | None:
    values = attrs.get(name.lower()) or []
    return text(values[0]) if values else None


def account_state(attrs: Any, now: dt.datetime) -> str:
    found = lowered(attrs)
    uac, computed, expires = (_int(first_text(found, name)) for name in STATE_ATTRIBUTES)
    if uac is None or computed is None or expires is None:
        return "unreadable"
    if uac & ACCOUNTDISABLE:
        return "disabled"
    if expires not in NEVER and filetime(expires) <= now:
        return "expired"
    if computed & LOCKOUT:
        return "locked"
    if computed & PASSWORD_EXPIRED:
        return "password_expired"
    return ""


def filetime(value: int) -> dt.datetime:
    """A Windows FILETIME (100 ns since 1601); past datetime's range: its end (or start)."""
    try:
        return FILETIME_EPOCH + dt.timedelta(microseconds=value // 10)
    except OverflowError:
        edge = dt.datetime.max if value > 0 else dt.datetime.min
        return edge.replace(tzinfo=dt.UTC)


def object_id(attrs: Any) -> str | None:
    """The object's ID as hex, or None when the entry carries neither attribute in a readable form."""
    found = lowered(attrs)
    guid = (found.get("objectguid") or [None])[0]
    if guid is not None:
        raw = guid if isinstance(guid, bytes | bytearray) else None
        if raw is not None and len(raw) == GUID_BYTES:
            return bytes(raw).hex()
        if raw is None:  # a client that decoded it already: "{...}" or a plain UUID
            try:
                return uuid.UUID(str(guid).strip("{}")).bytes_le.hex()
            except ValueError:
                pass
    entry_uuid = first_text(found, "entryUUID")
    if entry_uuid is not None:
        hex_value = entry_uuid.replace("-", "").lower()
        if is_object_id(hex_value):
            return hex_value
    return None


def is_object_id(value: str) -> bool:
    return len(value) == 2 * GUID_BYTES and all(c in "0123456789abcdef" for c in value)


def display_id(stored: str, *, active_directory: bool) -> str:
    """The stored ID as the directory shows it: objectGUID as Get-ADUser writes it (its first three parts' bytes
    reversed), any other directory's as a plain UUID; what isn't an ID as stored."""
    if not is_object_id(stored or ""):
        return stored or ""
    raw = bytes.fromhex(stored)
    return str(uuid.UUID(bytes_le=raw) if active_directory else uuid.UUID(bytes=raw))


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None
