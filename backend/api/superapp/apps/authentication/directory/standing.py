"""Is a directory account allowed in, and with which role? Asked with the service account, never with the user's
password: the password sign-in asks it after the password was accepted, and the checks after the sign-in (live.py)
ask it on their own.

    standing(email) -> Standing(ok, reason, role, object_id)

``reason`` is "" when ok, else one of ``REASONS``:

- "off": directory sign-in is off; "not_set_up": on, but its settings can't be used (config.problems);
- "unreachable": the directory didn't answer, or refused the service account, at any step;
- "gone": no entry for the email; "ambiguous": more than one;
- "disabled", "expired", "locked", "password_expired", "unreadable": Active Directory's account state (state.py);
- "no_group": in none of the mapped groups.

The entry is found by its email, as at a password sign-in. Writes nothing and never raises.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass, field
from typing import Final

from . import client
from .config import Config, load
from .state import account_state, object_id

logger = logging.getLogger(__name__)

REASONS: Final = (
    "off",
    "not_set_up",
    "unreachable",
    "gone",
    "ambiguous",
    "disabled",
    "expired",
    "locked",
    "password_expired",
    "unreadable",
    "no_group",
)
NO_ENTRY: Final = frozenset({"off", "not_set_up", "unreachable", "gone", "ambiguous"})


@dataclass(frozen=True)
class Standing:
    ok: bool
    reason: str
    role: str = ""  # when ok: the highest role of the mapped groups the user is in ("" for none)
    object_id: str | None = None  # which directory object answered, once one was found
    dn: str = ""
    attrs: dict = field(default_factory=dict, repr=False)
    groups: frozenset = frozenset()


def role_for(config: Config, groups: set[str]) -> tuple[bool, str]:
    """(in a mapped group, the highest role of those groups)."""
    from .. import roles

    mapped = [role for dn, role in config.groups if dn in groups]
    if not mapped:
        return False, ""
    ranks = {role.key: index for index, role in enumerate(roles.configured())} if roles.enabled() else {}
    keyed = [role for role in mapped if role in ranks]
    return True, (max(keyed, key=ranks.__getitem__) if keyed else "")


def evaluate(connection, config: Config, email: str) -> Standing:
    """The lookup itself, on a connection bound as the service account. Raises client.DirectoryUnreachable."""
    found = client.find_users(connection, config, email)
    if not found:
        return Standing(ok=False, reason="gone")
    if len(found) > 1:
        return Standing(ok=False, reason="ambiguous")
    return judge(connection, config, found[0])


def judge(connection, config: Config, entry: client.Entry) -> Standing:
    """One entry's account state and groups."""
    found_id = object_id(entry.attrs)
    common = {"object_id": found_id, "dn": entry.dn, "attrs": entry.attrs}
    if config.active_directory:
        reason = account_state(client.state_of(connection, entry.dn), dt.datetime.now(dt.UTC))
        if reason:
            return Standing(ok=False, reason=reason, **common)
    groups = client.groups_of(connection, config, entry)
    allowed, role = role_for(config, groups)
    if not allowed:
        return Standing(ok=False, reason="no_group", groups=frozenset(groups), **common)
    return Standing(ok=True, reason="", role=role, groups=frozenset(groups), **common)


def standing(email: str) -> Standing:
    try:
        config, issues = load()
    except Exception as exc:  # noqa: BLE001 - a broken install: not ok, never a 500
        config, issues = None, [f"{type(exc).__name__}: {exc}"]
    if config is None:
        if issues:
            logger.warning("Directory standing: directory sign-in is not usable (%s)", "; ".join(issues))
            return Standing(ok=False, reason="not_set_up")
        return Standing(ok=False, reason="off")
    connection = None
    try:
        connection = client.service_connection(config)
        return evaluate(connection, config, email)
    except client.DirectoryUnreachable as exc:
        logger.warning("Directory standing: the directory can't be asked (%s)", exc)
        return Standing(ok=False, reason="unreachable")
    except Exception as exc:  # noqa: BLE001 - never a 500: not ok
        logger.warning("Directory standing failed: %s: %s", type(exc).__name__, exc)
        return Standing(ok=False, reason="unreachable")
    finally:
        client.close(connection)
