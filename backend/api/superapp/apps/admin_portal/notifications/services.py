"""The one way to tell people about something, and what the bell reads.

    notify(recipients, title, *, body="", kind="update", level="info", link="")   make them (skips who muted the kind)
    mark_read(user, ids=None)       mark some (or all) of a person's notifications read
    dismiss(user, ids)              remove some of a person's notifications (the × on a row)
    unread_count(user)              how many are unread (kept per person in the shell's cache)
    recent(user, kind=None, limit=20)   the newest, unread "action required" ones first

The bell's numbers (unread, the newest id) are one value per person in the shell's cache (ui/shell.py, the same key
the page's shell reads with its other values in one query); every change here forgets it, so the next read counts
again.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.core.cache import caches
from django.db import models, transaction
from django.db.models import Count, Max, Q

from ..ui import shell
from .models import Kind, Level, Notification, NotificationPreference

if TYPE_CHECKING:
    from collections.abc import Iterable

    from django.http import HttpRequest

CACHE_NAME = "notifications"
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class BellState:
    """What the bell shows: how many are unread and the newest one's id (0: none yet)."""

    unread: int = 0
    latest: int = 0

    @property
    def etag(self) -> str:
        return f"{self.unread}-{self.latest}"


def _cache() -> Any:
    return caches[getattr(settings, "SUPERAPP_UI_CACHE", "default")]


def _count(user_pk: Any) -> BellState:
    found = Notification.objects.filter(recipient_id=user_pk).aggregate(
        unread=Count("id", filter=Q(read_at__isnull=True)), latest=Max("id")
    )
    return BellState(unread=found["unread"], latest=found["latest"] or 0)


def _forget(user_pks: Iterable[Any]) -> None:
    keys = [shell.key(CACHE_NAME, pk) for pk in user_pks]
    if not keys:
        return
    try:
        _cache().delete_many(keys)
    except Exception as error:  # noqa: BLE001 - the kept value expires by itself (shell.SECONDS)
        log.warning("The UI cache can't be reached (%s): the bell may lag behind.", error)


def forget(user_pks: Iterable[Any]) -> None:
    """The bell's numbers of these people changed: forget them now, and again once the transaction commits (a page
    that counted in between counted the old rows)."""
    pks = list(user_pks)
    _forget(pks)
    transaction.on_commit(partial(_forget, pks))


def bell_state(request: HttpRequest) -> BellState:
    """The signed-in person's bell, read with the shell's other values (one cache query per page)."""
    user_pk = request.user.pk
    return shell.cached(request, CACHE_NAME, partial(_count, user_pk))


def fresh_bell_state(user: Any) -> BellState:
    """Counted now (after a change in this request), and kept for the next pages."""
    state = _count(user.pk)
    kept = shell.key(CACHE_NAME, user.pk)
    try:
        _cache().set(kept, (kept, state), shell.SECONDS)
    except Exception as error:  # noqa: BLE001 - counted anyway
        log.warning("The UI cache can't be reached (%s).", error)
    return state


def unread_count(user: Any) -> int:
    """How many of the person's notifications are unread (from the shell's cache when it has them)."""
    kept = shell.key(CACHE_NAME, user.pk)
    try:
        found = _cache().get(kept)
    except Exception:  # noqa: BLE001 - counted instead
        found = None
    if isinstance(found, tuple) and len(found) == 2 and found[0] == kept and isinstance(found[1], BellState):
        return found[1].unread
    return fresh_bell_state(user).unread


def _user_pks(recipients: Any) -> list[Any]:
    """The recipients' keys, each once, in their order: a user, a queryset or any iterable of users."""
    if isinstance(recipients, models.Model):
        return [recipients.pk]
    if isinstance(recipients, models.QuerySet):
        return list(dict.fromkeys(recipients.values_list("pk", flat=True)))
    return list(dict.fromkeys(user.pk for user in recipients))


def muted(user_pks: Iterable[Any], kind: str) -> set[Any]:
    """Who of these turned the kind off in the app (Settings > Personal > Notifications)."""
    return set(
        NotificationPreference.objects.filter(user_id__in=list(user_pks), kind=kind, in_app=False).values_list(
            "user_id", flat=True
        )
    )


def notify(
    recipients: Any,
    title: str,
    *,
    body: str = "",
    kind: str = Kind.UPDATE,
    level: str = Level.INFO,
    link: str = "",
) -> list[Notification]:
    """Tell each recipient (a user, a queryset or any iterable of users) about something: one notification each, in
    one insert. People who turned this kind off in the app get none. ``link`` is a path on this site
    ("/portal/orders/12/"); a title over 140 characters, an unknown kind or level, or a link to another site raises
    ValidationError before anything is written."""
    pks = _user_pks(recipients)
    Notification(title=title, body=body, kind=kind, level=level, link=link).full_clean(exclude=["recipient"])
    if not pks:
        return []
    off = muted(pks, kind)
    wanted = [pk for pk in pks if pk not in off]
    made = Notification.objects.bulk_create(
        [Notification(recipient_id=pk, title=title, body=body, kind=kind, level=level, link=link) for pk in wanted]
    )
    forget(wanted)
    return made


def mark_read(user: Any, ids: Iterable[Any] | None = None) -> int:
    """Mark the person's notifications read: these ids (others' ids are passed over), or all with None. Returns how
    many were unread."""
    found = Notification.objects.for_user(user)
    if ids is not None:
        found = found.filter(pk__in=list(ids))
    changed = found.mark_read()
    if changed:
        forget([user.pk])
    return changed


def dismiss(user: Any, ids: Iterable[Any]) -> int:
    """Remove these of the person's notifications (others' ids are passed over); how many were removed."""
    removed, _by_model = Notification.objects.for_user(user).filter(pk__in=list(ids)).delete()
    if removed:
        forget([user.pk])
    return removed


def recent(user: Any, kind: str | None = None, limit: int = 20) -> list[Notification]:
    """The person's newest notifications (of one kind, or all), unread "action required" ones first."""
    return list(Notification.objects.for_user(user).of_kind(kind).needing_action_first()[:limit])


def preferences_of(user: Any) -> dict[str, dict[str, bool]]:
    """Per kind, whether the person wants it in the app and by email (no choice yet: in the app, not by email)."""
    found = {pref.kind: pref for pref in NotificationPreference.objects.filter(user=user)}
    defaults = {field: NotificationPreference._meta.get_field(field).default for field in ("in_app", "email")}
    return {
        kind: {field: getattr(found[kind], field) if kind in found else default for field, default in defaults.items()}
        for kind in Kind.values
    }


def save_preferences(user: Any, choices: dict[str, dict[str, bool]]) -> None:
    """Store the person's choice per kind (``{"update": {"in_app": False, "email": True}, ...}``)."""
    with transaction.atomic():
        for kind, values in choices.items():
            NotificationPreference.objects.update_or_create(user=user, kind=Kind(kind), defaults=values)
