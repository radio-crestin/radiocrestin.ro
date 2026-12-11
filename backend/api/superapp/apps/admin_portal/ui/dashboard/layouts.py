"""Each person's arrangement of a dashboard (admin_portal.DashboardLayout): the widget slugs in their order.

    arrangement(request, page, widgets)   what the person sees: their saved slugs they may still see, else the defaults
    save(user, page, slugs)               keep a new arrangement (one row per person and dashboard)
    choose(current, chosen)               the catalogue's Apply: kept ones stay in place, new ones go at the end
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.db import transaction

from ..models import DashboardLayout
from .registry import defaults

if TYPE_CHECKING:
    from collections.abc import Iterable

    from django.http import HttpRequest

    from .registry import Widget


def stored(user: Any, page: str) -> list[str] | None:
    """The person's saved slugs (None: never saved, the defaults apply)."""
    found = DashboardLayout.objects.filter(user=user, page=page).values_list("layout", flat=True).first()
    return [slug for slug in found if isinstance(slug, str)] if isinstance(found, list) else None


def arrangement(request: HttpRequest, page: str, widgets: dict[str, Widget]) -> list[str]:
    """The slugs the person sees, in order: their saved ones they may still see (a widget gone from the code, or one
    they lost the permission for, drops out), else the dashboard's defaults. Read once per request."""
    memo: dict[str, list[str]] = request.__dict__.setdefault("_ui_dashboard_layout", {})
    if page not in memo:
        saved = stored(request.user, page)
        chosen = defaults(widgets) if saved is None else saved
        memo[page] = list(dict.fromkeys(slug for slug in chosen if slug in widgets))
    return memo[page]


def choose(current: Iterable[str], chosen: Iterable[str]) -> list[str]:
    """The catalogue's choice applied to the current arrangement: the ones still chosen keep their place, the newly
    chosen follow in the catalogue's order."""
    picked = list(dict.fromkeys(chosen))
    kept = [slug for slug in current if slug in picked]
    return kept + [slug for slug in picked if slug not in kept]


def save(user: Any, page: str, slugs: Iterable[str]) -> list[str]:
    """Keep the person's arrangement of the dashboard (each slug once); the row is made on the first save."""
    layout = list(dict.fromkeys(slugs))
    with transaction.atomic():
        DashboardLayout.objects.update_or_create(user=user, page=page, defaults={"layout": layout})
    return layout
