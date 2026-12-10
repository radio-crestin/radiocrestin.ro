"""What the General settings group changes: the site name in the admin and the time zone of every page."""

from __future__ import annotations

import logging
import zoneinfo
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.db import DatabaseError
from django.utils import timezone

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.http import HttpRequest, HttpResponse

logger = logging.getLogger(__name__)


def _general() -> Any:
    from .models import GeneralSettings  # noqa: PLC0415

    try:
        return GeneralSettings.load()
    except DatabaseError:  # before migrate, or while the database is away: the project's own values
        return None


def time_zone() -> str:
    """The time zone set in General; "" while none (or one this server doesn't know) is set."""
    general = _general()
    name = getattr(general, "time_zone", "") or ""
    if not name:
        return ""
    try:
        zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        logger.warning("The time zone %r of the General settings is unknown here; using TIME_ZONE.", name)
        return ""
    return name


class SiteName:
    """``UNFOLD["SITE_HEADER"]`` / ``["SITE_TITLE"]``: the site name set in General, else the project's.

    Unfold calls it with the request on every admin page. ``str()`` gives the project's name without a database
    read, for places that render without one (the error pages).
    """

    def __init__(self, fallback: Any) -> None:
        self.fallback = fallback

    def __call__(self, request: HttpRequest | None = None) -> str:
        fallback = self.fallback(request) if callable(self.fallback) else self.fallback
        general = _general()
        return str(getattr(general, "site_name", "") or fallback or "")

    def __str__(self) -> str:
        return str(self.fallback if not callable(self.fallback) else "")

    def __eq__(self, other: object) -> bool:
        if isinstance(other, SiteName):
            return self.fallback == other.fallback
        return str(self) == other

    def __hash__(self) -> int:
        return hash(str(self))

    def __repr__(self) -> str:
        return f"SiteName({self.fallback!r})"


class TimeZoneMiddleware:
    """Every admin page shows its dates and times in the time zone set in General (none set: ``TIME_ZONE``)."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        name = time_zone()
        if not name or name == settings.TIME_ZONE:
            return self.get_response(request)
        timezone.activate(zoneinfo.ZoneInfo(name))
        try:
            return self.get_response(request)
        finally:
            timezone.deactivate()
