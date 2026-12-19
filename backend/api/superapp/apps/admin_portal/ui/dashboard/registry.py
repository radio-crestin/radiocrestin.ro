"""The widgets a dashboard can show: each app registers its own from its ``ready()``, and each
person picks and orders them on the page ("+ Add", "Edit").

    register_widget(
        "gross_volume", _("Gross volume"), page="home", group=_("Payments"), kind="metric", span=2, default=True,
        compute=lambda query: gross_volume(query.window),        # the numbers: one aggregate query
        render=lambda data, query: MetricCard(...),              # what draws them: a chart object (optional)
        permission="shop.view_payment", info=_("Captured payments, before refunds."),
        href="admin:shop_payment_changelist", version=data_version,
    )

A widget the person may not see is neither on their dashboard nor in its catalogue, and its fragment answers 403.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from django.urls import NoReverseMatch, reverse
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from ...components.charts.placeholder import KINDS as PLACEHOLDERS

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence

    from django.http import HttpRequest
    from django.utils.functional import Promise

    from ..views import Permission
    from .periods import Window

type Kind = Literal["metric", "chart", "list"]
# A card's width in the grid's 6 columns (a third, a half, two thirds, the whole row) and its name in the card's size
# menu; a widget's `span` is its default, and each person can give a card another (layouts.resize).
SIZES = {2: _("Small"), 3: _("Medium"), 4: _("Large"), 6: _("Full width")}
SPANS = tuple(SIZES)
# A card's height in the grid's rows (300 px each); a widget's `rows` is its default, each person can give another.
HEIGHTS = (1, 2, 3)
KINDS = ("metric", "chart", "list")
SKELETONS = {
    "metric": "ui/dashboard/skeletons/metric.html",
    "chart": "ui/dashboard/skeletons/chart.html",
    "list": "ui/dashboard/skeletons/list.html",
}


@dataclass(frozen=True)
class WidgetQuery:
    """What a widget is computed for: the request (its user), the toolbar's window and filters, and now; ``render``
    also gets ``updated``, when the numbers it draws were computed ("Updated 11:05")."""

    request: HttpRequest
    window: Window
    filters: dict[str, str]
    now: datetime
    updated: datetime | None = None

    @property
    def user(self) -> Any:
        return self.request.user


@dataclass(frozen=True)
class Widget:
    """One widget of one dashboard. ``compute(query)`` returns its data (cached: plain values, dataclasses, model
    instances); ``render(data, query)`` turns it into what the card shows (a chart object) and ``template`` draws the
    body from ``data`` / ``chart`` instead (a list's rows; its context: fragments.py ``WidgetFragment.context``). A
    "metric" widget's ``render`` returns a MetricCard: the whole card. ``empty(data)`` says when to show its
    ``empty_text`` instead ("No new messages"; default "No data"), or the words a callable ``empty_text(data)`` gives
    when the reason can differ (data it couldn't count, nothing counted yet), in a pill over a shaded chart of its kind
    (``placeholder``: components/charts/placeholder.py; default a metric's number and line, a chart's line, a list's
    rows):

        register_widget("listeners", _("Listeners"), compute=listeners, empty=lambda data: not data.total,
                        empty_text=lambda data: _("Not reported") if data.silent else _("Nobody listened yet"),
                        placeholder="bar")
    """

    slug: str
    title: str | Promise
    compute: Callable[[WidgetQuery], Any]
    page: str = "home"
    span: int = 2
    rows: int = 1
    kind: Kind = "metric"
    render: Callable[[Any, WidgetQuery], Any] | None = None
    template: str = ""
    skeleton: str = ""
    permission: Permission = None  # ui/views.py: a permission, several, or a callable(request)
    group: str | Promise = field(default_factory=lambda: _("Other"))  # its heading in "Add charts"
    info: str | Promise = ""  # the (i) tooltip beside its title
    href: str | Callable[[WidgetQuery], str] = ""  # a URL name or path ("View more"), or a callable
    link_label: str | Promise = ""  # default: "View more" (a list of Rows: "3 of 12 results")
    empty: Callable[[Any], bool] | None = None
    empty_text: str | Promise | Callable[[Any], str | Promise] = ""  # the empty card's words (empty_words)
    placeholder: str = ""  # the shaded chart under them: line, area, bar, meter, donut, metric, list ("": the kind's)
    default: bool = False  # on the dashboard of somebody who never changed it
    filtered: bool = True  # follows the toolbar's window (else one cache entry for every window)
    per_user: bool = False  # its numbers differ per person (else per set of permissions)
    timeout: int = 60  # seconds its numbers are kept
    version: Callable[[], Any] | None = None  # changes when the data does: kept numbers are left behind at once

    def placeholder_kind(self) -> str:
        """The shaded chart an empty card draws: ``placeholder``, else the kind's (a metric's, a line, a list's)."""
        return self.placeholder or {"metric": "metric", "chart": "line", "list": "list"}[self.kind]

    def skeleton_template(self) -> str:
        return self.skeleton or SKELETONS[self.kind]

    def allowed(self, request: HttpRequest) -> bool:
        from ..views import allowed  # noqa: PLC0415

        return allowed(request, self.permission)

    def link(self, query: WidgetQuery) -> str:
        """The card's "View more" URL ("" for none)."""
        target = self.href(query) if callable(self.href) else self.href
        if not target or target.startswith("/"):
            return target or ""
        try:
            return reverse(target)
        except NoReverseMatch:
            return ""

    def link_text(self) -> str | Promise:
        return self.link_label or _("View more")

    def empty_words(self, data: Any) -> str | Promise:
        """The empty card's words for this data: ``empty_text``, or what it says of the data when it is a callable
        ("" for the default, "No data")."""
        return (self.empty_text(data) if callable(self.empty_text) else self.empty_text) or ""

    def is_empty(self, data: Any) -> bool:
        if self.empty is not None:
            return bool(self.empty(data))
        return data is None or (isinstance(data, list | tuple | dict | Rows) and not data)


@dataclass(frozen=True)
class Rows:
    """A list widget's data: the rows it shows and how many there are in all; its card's foot then reads "3 of 12
    results", the count a link to the widget's ``href``. Iterates, counts and tests empty as its rows do. Its template
    draws the rows with the ``el-wlist`` classes (example/superapp/apps/showcase/templates/showcase/widgets/)."""

    rows: Sequence[Any]
    total: int

    def __iter__(self) -> Iterator[Any]:
        return iter(self.rows)

    def __len__(self) -> int:
        return len(self.rows)

    def __bool__(self) -> bool:
        return bool(self.rows)


_WIDGETS: dict[str, dict[str, Widget]] = {}  # page -> slug -> widget, in the order registered


def register_widget(slug: str, title: str | Promise, **options: Any) -> Widget:
    """Add a widget to a dashboard (``page``, default "home"); registering the same slug again replaces it."""
    widget = Widget(slug, title, **options)
    if widget.span not in SPANS:
        msg = f"Widget {slug!r}: span must be one of {SPANS}, not {widget.span!r}."
        raise ValueError(msg)
    if widget.rows not in HEIGHTS:
        msg = f"Widget {slug!r}: rows must be one of {HEIGHTS}, not {widget.rows!r}."
        raise ValueError(msg)
    if widget.kind not in KINDS:
        msg = f"Widget {slug!r}: kind must be one of {KINDS}, not {widget.kind!r}."
        raise ValueError(msg)
    if widget.placeholder and widget.placeholder not in PLACEHOLDERS:
        msg = f"Widget {slug!r}: placeholder must be one of {PLACEHOLDERS}, not {widget.placeholder!r}."
        raise ValueError(msg)
    if callable(widget.empty_text) and not _takes_one(widget.empty_text):
        msg = f"Widget {slug!r}: empty_text must be words, or a callable of the widget's data (one argument)."
        raise ValueError(msg)
    _WIDGETS.setdefault(widget.page, {})[slug] = widget
    return widget


# A page's own query parameters beside the dates (radiocrestin.ro, for upstream: a partner's home filters by one
# of its stations; DashboardFilters.extra / extra_key, board(chips=)).
_PARAMS: dict[str, tuple[str, ...]] = {}  # page -> its own query parameters


def register_dashboard_params(page: str, *names: str) -> None:
    """Query parameters of the page's own (``?station=12``) beside the toolbar's dates: the toolbar keeps them, every
    widget's fragment gets them (``query.request.GET``) and its cache key counts them. The page draws their control
    (``board(..., chips=)``) and checks their values."""
    _PARAMS[page] = tuple(names)


def dashboard_params(page: str) -> tuple[str, ...]:
    return _PARAMS.get(page, ())


def _takes_one(function: Callable[..., Any]) -> bool:
    """Whether `function` can be called with one argument (the widget's data), checked when it is registered rather
    than the first time a card has nothing to show."""
    try:
        inspect.signature(function).bind(None)
    except TypeError:
        return False
    except ValueError:  # no signature to read (a builtin): it is called as given
        return True
    return True


def unregister_widget(page: str, slug: str) -> None:
    _WIDGETS.get(page, {}).pop(slug, None)


def registered(page: str) -> list[Widget]:
    """Every widget of the dashboard, in the order registered."""
    return list(_WIDGETS.get(page, {}).values())


def known(page: str) -> bool:
    return page in _WIDGETS


def permitted(request: HttpRequest, page: str) -> dict[str, Widget]:
    """The widgets of the dashboard the request's user may see, by slug, in the order registered."""
    return {widget.slug: widget for widget in registered(page) if widget.allowed(request)}


def defaults(widgets: dict[str, Widget]) -> list[str]:
    """The default arrangement: the widgets marked ``default`` (all of them when none is)."""
    chosen = [slug for slug, widget in widgets.items() if widget.default]
    return chosen or list(widgets)


def height_name(rows: int) -> str:
    """A height's name in a card's size menu ("2 rows")."""
    return ngettext("%(count)d row", "%(count)d rows", rows) % {"count": rows}
