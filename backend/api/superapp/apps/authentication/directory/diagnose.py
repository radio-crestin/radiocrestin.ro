"""The connection test of the directory admin page: the saved settings, step by step, optionally for one email.

Each step says what it found in plain words, never a password. It stops at the first failed step, since the next
ones depend on it. Nothing is saved and nobody signs in.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, ngettext

from . import client
from .config import config_of, problems
from .standing import role_for
from .state import account_state, display_id, first_text, lowered, object_id


@dataclass(frozen=True)
class Step:
    key: str
    title: str
    ok: bool
    detail: str


REASON_WORDS = {
    "disabled": gettext_lazy("disabled"),
    "expired": gettext_lazy("expired"),
    "locked": gettext_lazy("locked out"),
    "password_expired": gettext_lazy("its password expired"),
    "unreadable": gettext_lazy(
        "its state can't be read (userAccountControl, accountExpires, msDS-User-Account-Control-Computed)"
    ),
}


def diagnose(row, email: str = "") -> list[Step]:
    steps: list[Step] = []
    issues = problems(row, mappings=list(row.groups.all())) if row.enabled else []
    if not row.enabled:
        steps.append(
            Step("settings", _("Settings"), True, _("Directory sign-in is off; the test uses the saved values."))
        )
    elif issues:
        steps.append(Step("settings", _("Settings"), False, " ".join(issues)))
        return steps
    else:
        steps.append(Step("settings", _("Settings"), True, _("Complete.")))
    config = config_of(row)
    if not config.urls or not config.bind_dn or not config.bind_password:
        steps.append(
            Step("connect", _("Service account"), False, _("Give the servers, the service account and its password."))
        )
        return steps
    connection = None
    try:
        try:
            connection = client.service_connection(config)
        except client.DirectoryUnreachable as exc:
            steps.append(
                Step(
                    "connect",
                    _("Service account"),
                    False,
                    _("Could not connect or sign in: %(error)s") % {"error": exc},
                )
            )
            return steps
        steps.append(
            Step(
                "connect",
                _("Service account"),
                True,
                _("Connected to %(urls)s and signed in as %(dn)s.")
                % {"urls": ", ".join(config.urls), "dn": config.bind_dn},
            )
        )
        if not email:
            return steps
        try:
            found = client.find_users(connection, config, email)
        except client.DirectoryUnreachable as exc:
            steps.append(Step("user", _("User"), False, _("The user search failed: %(error)s") % {"error": exc}))
            return steps
        if len(found) != 1:
            detail = _("No entry has this email.") if not found else _("More than one entry has this email.")
            steps.append(Step("user", _("User"), False, detail))
            return steps
        entry = found[0]
        found_id = object_id(entry.attrs)
        shown_id = display_id(found_id, active_directory=config.active_directory) if found_id else _("none readable")
        name = " ".join(
            filter(None, (first_text(lowered(entry.attrs), "givenName"), first_text(lowered(entry.attrs), "sn")))
        )
        steps.append(
            Step(
                "user",
                _("User"),
                True,
                _("%(dn)s %(name)s, directory object %(id)s")
                % {"dn": entry.dn, "name": f"({name})" if name else "", "id": shown_id},
            )
        )
        if config.active_directory:
            state = account_state(client.state_of(connection, entry.dn), dt.datetime.now(dt.UTC))
            if state:
                steps.append(
                    Step(
                        "state",
                        _("Account state"),
                        False,
                        _("The account is %(state)s.") % {"state": str(REASON_WORDS.get(state, state))},
                    )
                )
                return steps
            steps.append(Step("state", _("Account state"), True, _("Enabled, not expired, not locked.")))
        groups = client.groups_of(connection, config, entry)
        allowed, role = role_for(config, groups)
        mapped = [dn for dn, _role in config.groups if dn in groups]
        if not allowed:
            steps.append(
                Step(
                    "groups",
                    _("Groups"),
                    False,
                    ngettext(
                        "In none of the mapped groups (%(count)d group found).",
                        "In none of the mapped groups (%(count)d groups found).",
                        len(groups),
                    )
                    % {"count": len(groups)},
                )
            )
            return steps
        steps.append(Step("groups", _("Groups"), True, _("Member of %(groups)s.") % {"groups": "; ".join(mapped)}))
        steps.append(
            Step(
                "result",
                _("Would sign in"),
                True,
                _("With the role %(role)s.") % {"role": role} if role else _("Without a role."),
            )
        )
    finally:
        client.close(connection)
    return steps
