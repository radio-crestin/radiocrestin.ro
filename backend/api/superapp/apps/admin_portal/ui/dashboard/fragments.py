"""One widget for one request (views.WidgetView): its numbers cached server side, its ETag and Last-Modified, so a
repeat is a 304 without a query (DESIGN_SYSTEM.md §19).

The numbers are kept ``widget.timeout`` seconds in the shell's cache (``SUPERAPP_UI_CACHE``) under a key made of the
dashboard, the widget, who may see what (the person's permissions, or the person for a ``per_user`` widget), the
window, the time zone and the widget's ``version()``; they are stored with the moment they were computed, which is the
Last-Modified and part of the ETag. A change that moves ``version()`` (a save) leaves every kept entry behind at once.
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.core.cache import caches
from django.utils import timezone, translation

from ...components.charts import ChartPlaceholder
from ..htmx import is_htmx
from .filters import DashboardFilters
from .registry import Rows, WidgetQuery

if TYPE_CHECKING:
    from django.http import HttpRequest

    from .registry import Widget


def _cache() -> Any:
    return caches[getattr(settings, "SUPERAPP_UI_CACHE", "default")]


def fingerprint(*parts: object) -> str:
    """A short stable hash of ``parts``, for cache keys and ETags."""
    return hashlib.blake2b("|".join(map(str, parts)).encode(), digest_size=10).hexdigest()


def audience(user: Any, widget: Widget) -> str:
    """Whom the widget's numbers are the same for: this person (``per_user``), or everyone with these permissions."""
    if widget.per_user:
        return f"user-{user.pk}"
    if user.is_superuser:
        return "superuser"
    return fingerprint(*sorted(user.get_all_permissions()))


class WidgetFragment:
    """The widget's filters, cache key, data (computed once per request), ETag and Last-Modified."""

    def __init__(self, request: HttpRequest, widget: Widget) -> None:
        self.request = request
        self.widget = widget
        self.filters = DashboardFilters(request.GET, page=widget.page)
        self.query = WidgetQuery(request, self.filters.window(), self.filters.values, timezone.localtime())
        self._kept: tuple[datetime, Any] | None = None

    def cache_key(self) -> str:
        widget = self.widget
        version = widget.version() if widget.version else "-"
        return "ui-dash:" + fingerprint(
            widget.page, widget.slug, audience(self.request.user, widget),
            self.filters.key() if widget.filtered else self.filters.extra_key() or "-",
            timezone.get_current_timezone_name(), version,
        )  # fmt: skip

    def kept(self) -> tuple[datetime, Any]:
        """(when computed, data): from the cache, or computed now and kept."""
        if self._kept is None:
            key = self.cache_key()
            found = _cache().get(key)
            if not (isinstance(found, tuple) and len(found) == 2 and isinstance(found[0], datetime)):
                found = (datetime.now(tz=UTC).replace(microsecond=0), self.widget.compute(self.query))
                _cache().set(key, found, self.widget.timeout)
            self._kept = found
        return self._kept

    def etag(self) -> str:
        computed, _data = self.kept()
        shape = "fragment" if is_htmx(self.request) else "page"
        return fingerprint(self.cache_key(), computed.isoformat(), translation.get_language(), shape)

    def last_modified(self) -> datetime:
        return self.kept()[0]

    def context(self) -> dict[str, Any]:
        computed, data = self.kept()
        widget = self.widget
        empty = widget.is_empty(data)
        drawn = replace(self.query, updated=timezone.localtime(computed))
        chart = widget.render(data, drawn) if widget.render and not empty else None
        return {
            "placeholder": ChartPlaceholder(widget.placeholder_kind()) if empty else None,
            "widget": widget,
            "data": data,
            "chart": chart,
            "empty": empty,
            "empty_text": widget.empty_words(data) if empty else "",  # the dashed box's words ("" for "No data")
            "query": self.query,
            "filters": self.filters.values,
            "link": widget.link(self.query),
            "updated": computed,
            "counted": isinstance(data, Rows) and not empty,  # the foot reads "3 of 12 results"
        }


def fragment_for(request: HttpRequest, widget: Widget) -> WidgetFragment:
    """The request's fragment, made once (the ETag, Last-Modified and the view share it)."""
    made = getattr(request, "_ui_widget_fragment", None)
    if made is None or made.widget is not widget:
        made = WidgetFragment(request, widget)
        request._ui_widget_fragment = made  # type: ignore[attr-defined]
    return made
