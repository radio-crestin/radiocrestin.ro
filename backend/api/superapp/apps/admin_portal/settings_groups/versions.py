"""The settings groups each process keeps (``SettingsGroup.load``): a group is read again once its
``SettingsVersion`` moved.

No cache service is involved, so reading a setting never fails because another service is down, and every process
(web, workers, commands) sees a change at its next read: a save bumps the group's version in the same transaction.
Within one web request the versions of all groups are read once (one query); outside a request, at each ``load()``.

A row read inside the transaction that changed it is not kept: if that transaction rolls back, the same version
number comes again later with other values. The request's memo lives in a context variable, so it is per request
under WSGI threads and ASGI tasks alike.
"""

from __future__ import annotations

import copy
import threading
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, TypeVar

from django.db import connection
from django.db.models import F

if TYPE_CHECKING:
    from .models import SettingsGroup

G = TypeVar("G", bound="SettingsGroup")

_KEPT: dict[str, tuple[int, Any]] = {}  # label -> (version, the row as read)
_LOCK = threading.Lock()
# This request's versions of every group (None: not read yet, or not in a request).
_REQUEST_VERSIONS: ContextVar[dict[str, int] | None] = ContextVar("superapp_settings_versions", default=None)
_IN_REQUEST: ContextVar[bool] = ContextVar("superapp_settings_in_request", default=False)
# The groups changed in the transaction that is still open.
_CHANGING: ContextVar[frozenset[str]] = ContextVar("superapp_settings_changing", default=frozenset())


def request_began(**_: Any) -> None:
    """A web request began (``request_started``, connected in apps.py)."""
    _IN_REQUEST.set(True)
    _REQUEST_VERSIONS.set(None)


def request_ended(**_: Any) -> None:
    """A web request ended (``request_finished``, connected in apps.py)."""
    _IN_REQUEST.set(False)
    _REQUEST_VERSIONS.set(None)


def _all_versions() -> dict[str, int]:
    from .models import SettingsVersion  # noqa: PLC0415

    return dict(SettingsVersion.objects.values_list("label", "version"))


def version_of(label: str) -> int:
    """One group's version: this request's (read once for all groups), else read now."""
    from .models import SettingsVersion  # noqa: PLC0415

    if _IN_REQUEST.get():
        memo = _REQUEST_VERSIONS.get()
        if memo is None:
            memo = _all_versions()
            _REQUEST_VERSIONS.set(memo)
        return int(memo.get(label, 0))
    found = SettingsVersion.objects.filter(label=label).values_list("version", flat=True).first()
    return int(found or 0)


def _changing() -> frozenset[str]:
    """The groups this context changed in the transaction still open (forgotten once no transaction is open)."""
    if not connection.in_atomic_block:
        _CHANGING.set(frozenset())
    return _CHANGING.get()


def loaded(model: type[G]) -> G:
    """The group as saved, or its defaults (unsaved) while it has no row. A copy: changing it changes nothing kept."""
    from .models import ROW  # noqa: PLC0415

    label = model._meta.label
    version = version_of(label)
    with _LOCK:
        kept = _KEPT.get(label)
    if kept is not None and kept[0] == version:
        return copy.deepcopy(kept[1])
    row = model._default_manager.filter(pk=ROW).first()
    if row is None:
        row = model(pk=ROW)
    if label not in _changing():
        with _LOCK:
            _KEPT[label] = (version, row)
    return copy.deepcopy(row)


def bump(model: type[SettingsGroup]) -> None:
    """In the save's transaction: every process reads the group again."""
    from .models import SettingsVersion  # noqa: PLC0415

    label = model._meta.label
    if not SettingsVersion.objects.filter(label=label).update(version=F("version") + 1):
        SettingsVersion.objects.get_or_create(label=label, defaults={"version": 1})
    _REQUEST_VERSIONS.set(None)  # this request reads its own change
    _CHANGING.set(_changing() | {label})
    with _LOCK:  # what this process kept of it is old now
        _KEPT.pop(label, None)


def forget_all() -> None:
    """Drop everything kept (tests): also what an earlier test's open transaction was changing."""
    with _LOCK:
        _KEPT.clear()
    _REQUEST_VERSIONS.set(None)
    _CHANGING.set(frozenset())
