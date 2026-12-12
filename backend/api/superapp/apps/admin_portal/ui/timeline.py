"""What happened to a record, newest first (themes/dashboard/DESIGN_SYSTEM.md §9 "Timeline"): its notes, its audit
events and the admin's own log of edits, merged into one list.

    timeline(request, obj, limit=100) -> [TimelineEntry]

Each entry has a `kind`:
- "note"     a note the team wrote on the record (ui/notes.py), with its text;
- "event"    something that happened to it: an audit event a service or an admin action recorded ("Payment refunded",
             "Invoice marked as paid"; audit/labels.py: a registered label names it), with its
             `details["summary"]` under it when it has one ("€50.00 · Requested by customer");
- "created"  its creation (an admin add, else its own created timestamp);
- "change"   an edit made in the admin ("Changed amount and description."): Django's LogEntry. The audit trail writes
             an entry for the same save; the two are one entry here.

The record page shows notes, events and the creation under "Recent activity" and the edits under "Events"; the
history page shows them all. Names are shown to whoever may read the audit trail (`admin_portal.view_auditevent`),
"A person" to everyone else; a note always names its author (a note is signed). A refused or failed attempt ("Tried
“Capture payment” on payment") shows only to those readers: anyone signed in can try an action on any ID, so it says
nothing about the record. Nothing the audit trail wrote on the record's ID before the record was created shows. An
admin adds entries of its own (derived from the record, e.g. "Payment started") with `get_ui_timeline`.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from django.utils.text import capfirst, get_text_list
from django.utils.translation import gettext as _

if TYPE_CHECKING:
    from django.http import HttpRequest
    from django.utils.safestring import SafeString

    from superapp.apps.admin_portal.ui.notes import Note

Kind = Literal["note", "event", "created", "change"]
# Entries read per source; the page shows fewer.
LIMIT = 100
# An audit entry and a LogEntry of one save are written within this many seconds of each other.
SAME_SAVE_SECONDS = 5
ACTIVITY_KINDS = ("note", "event", "created")


@dataclass(frozen=True)
class TimelineEntry:
    """One line of a record's timeline."""

    at: dt.datetime
    title: str
    kind: Kind = "event"
    by: str = ""
    # More words under the title (a note's text, what an edit changed); HTML only from format_html / render_note.
    body: SafeString | str = ""
    # The dot's colour: ok, bad, warn, info, brand or neutral.
    tone: str = "neutral"
    href: str = ""
    note: Note | None = field(default=None, compare=False)
    # Its icon (ui/icons.py); none: one for its kind and tone (shown_icon).
    icon: str = ""

    @property
    def shown_icon(self) -> str:
        if self.icon:
            return self.icon
        if self.kind != "event":
            return {"note": "message", "created": "plus", "change": "edit"}[self.kind]
        return {"ok": "check", "bad": "error", "warn": "warning", "info": "info"}.get(self.tone, "history")


def _names_shown(request: HttpRequest) -> bool:
    return bool(request.user.has_perm("admin_portal.view_auditevent"))


def _notes(obj: Any, limit: int) -> list[TimelineEntry]:
    from superapp.apps.admin_portal.ui.notes import Note  # noqa: PLC0415

    return [
        TimelineEntry(note.created, _("Note"), "note", by=note.author_name, body=note.html, tone="brand", note=note)
        for note in Note.objects.on(obj).select_related("author")[:limit]
    ]


def _audit(request: HttpRequest, obj: Any, limit: int) -> list[tuple[TimelineEntry, Any]]:
    """Its audit events, each with the actor's ID (to match a LogEntry of the same save)."""
    from superapp.apps.admin_portal.audit.admin import describe  # noqa: PLC0415
    from superapp.apps.admin_portal.audit.models import AuditEvent, Category, Result  # noqa: PLC0415
    from superapp.apps.admin_portal.ui.admin import _admin_url  # noqa: PLC0415

    names = _names_shown(request)
    name = capfirst(str(obj._meta.verbose_name))
    found = []
    events = AuditEvent.objects.filter(object_type=obj._meta.label_lower, object_id=str(obj.pk))
    if not names:  # a refused or failed attempt is the audit trail's, not what happened to the record
        events = events.filter(result=Result.SUCCESS)
    for event in events.order_by("-at")[:limit]:
        verb = event.action.rsplit(".", 1)[-1]
        changed = event.category == Category.CHANGE
        kind: Kind = "created" if changed and verb == "create" else "change" if changed else "event"
        if kind == "created":
            title = _("%(name)s created") % {"name": name}
        elif kind == "change":
            title = _("%(name)s updated") % {"name": name}
        else:
            title = describe(event)
        details = event.details if isinstance(event.details, dict) else {}
        fields = details.get("fields") if changed else None
        body = _changed(fields) if fields else str(details.get("summary") or "")
        by = (event.actor_label if names else _("A person")) if event.actor_label else _("System")
        tone = "bad" if event.result != Result.SUCCESS else "ok" if kind == "event" else "neutral"
        href = _admin_url(AuditEvent._meta, "change", event.pk) if names else ""
        found.append((TimelineEntry(event.at, title, kind, by=by, body=body, tone=tone, href=href), event.actor_id))
    return found


def _changed(fields: list[Any]) -> str:
    """"Changed amount and description." (as Django's log says it)."""
    from superapp.apps.admin_portal.ui.containers import lower_first  # noqa: PLC0415

    return _("Changed %(fields)s.") % {"fields": get_text_list([lower_first(name) for name in fields], _("and"))}


def _log(request: HttpRequest, obj: Any, limit: int) -> list[tuple[TimelineEntry, Any]]:
    """Django's log of edits made in the admin, each with its user's ID."""
    from django.contrib.admin.models import ADDITION, DELETION, LogEntry  # noqa: PLC0415
    from django.contrib.contenttypes.models import ContentType  # noqa: PLC0415

    names = _names_shown(request)
    name = capfirst(str(obj._meta.verbose_name))
    found = []
    entries = (
        LogEntry.objects.filter(content_type=ContentType.objects.get_for_model(obj), object_id=str(obj.pk))
        .select_related("user")
        .order_by("-action_time")
    )
    for entry in entries[:limit]:
        if entry.action_flag == DELETION:
            continue
        added = entry.action_flag == ADDITION
        kind: Kind = "created" if added else "change"
        title = _("%(name)s created") % {"name": name} if added else _("%(name)s updated") % {"name": name}
        body = "" if added else _log_words(entry)
        by = str(entry.user) if names else _("A person")
        found.append((TimelineEntry(entry.action_time, title, kind, by=by, body=body), entry.user_id))
    return found


def _log_words(entry: Any) -> str:
    """What an edit changed: "Changed amount and description." for the record's own fields (Django capitalises
    them: "Changed Description."), Django's own words for anything else (inline rows)."""
    import json  # noqa: PLC0415

    try:
        parts = json.loads(entry.change_message or "[]")
    except ValueError:
        return entry.get_change_message()
    if isinstance(parts, list) and parts and all(
        isinstance(part, dict) and set(part) == {"changed"} and set(part["changed"]) == {"fields"} for part in parts
    ):
        return _changed([name for part in parts for name in part["changed"]["fields"]])
    return entry.get_change_message()


def _same_save(audit: tuple[TimelineEntry, Any], log: tuple[TimelineEntry, Any]) -> bool:
    (event, actor), (entry, user) = audit, log
    close = abs((event.at - entry.at).total_seconds()) <= SAME_SAVE_SECONDS
    return close and event.kind == entry.kind and actor == user


def _created_from_field(obj: Any) -> TimelineEntry | None:
    """Its creation from its own timestamp (a created / auto_now_add field), for records added outside the admin."""
    from django.db import models  # noqa: PLC0415

    from superapp.apps.admin_portal.ui.record import TIMESTAMPS  # noqa: PLC0415

    for found in obj._meta.concrete_fields:
        if not isinstance(found, models.DateTimeField):
            continue
        if getattr(found, "auto_now_add", False) or found.name in TIMESTAMPS[:3]:
            value = getattr(obj, found.attname, None)
            if isinstance(value, dt.datetime):
                name = capfirst(str(obj._meta.verbose_name))
                return TimelineEntry(value, _("%(name)s created") % {"name": name}, "created")
    return None


def _creation(
    audit: list[tuple[TimelineEntry, Any]], log: list[tuple[TimelineEntry, Any]], obj: Any
) -> TimelineEntry | None:
    """The record's creation: the newest one the audit trail or the admin's log wrote (an ID can be used again),
    else its own timestamp."""
    written = [entry for entry, _who in audit + log if entry.kind == "created"]
    return max(written, key=lambda entry: entry.at) if written else _created_from_field(obj)


def timeline(request: HttpRequest, obj: Any, limit: int = LIMIT) -> list[TimelineEntry]:
    """The record's notes, audit events and admin edits, newest first (one entry per save)."""
    audit = _audit(request, obj, limit)
    log = _log(request, obj, limit)
    # A save the audit trail and the admin's log both wrote: the log's words ("Changed amount.") stay.
    audit = [item for item in audit if item[0].kind == "event" or not any(_same_save(item, other) for other in log)]
    creation = _creation(audit, log, obj)
    if creation is not None:  # an event written on its ID before the record existed is not about it
        born = creation.at - dt.timedelta(seconds=SAME_SAVE_SECONDS)  # what the creating save itself recorded stays
        audit = [item for item in audit if item[0].at >= born]
    entries = _notes(obj, limit) + [entry for entry, _actor in audit] + [entry for entry, _user in log]
    if not any(entry.kind == "created" for entry in entries) and creation is not None:
        entries.append(creation)
    entries.sort(key=lambda entry: entry.at, reverse=True)
    return entries[:limit]


def activity(entries: list[TimelineEntry]) -> list[TimelineEntry]:
    """What "Recent activity" shows: notes, events and the creation."""
    return [entry for entry in entries if entry.kind in ACTIVITY_KINDS]


def edits(entries: list[TimelineEntry]) -> list[TimelineEntry]:
    """What "Events" shows: the edits made in the admin."""
    return [entry for entry in entries if entry.kind == "change"]
