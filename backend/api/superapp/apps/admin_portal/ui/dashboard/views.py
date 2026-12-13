"""A dashboard's views (DESIGN_SYSTEM.md §8 Overview):

    DashboardPage           a page with "Your overview": the toolbar (filters, "+ Add", "Edit") and the person's widgets
    WidgetView              ui/dashboard/<page>/widgets/<slug>/   one widget: a fragment (htmx), else a page of its own
    CatalogueView           ui/dashboard/<page>/add/              "Add charts": every widget the person may add
    LayoutView              ui/dashboard/<page>/layout/           POST: keep the person's arrangement, or a card's size

Every view is the admin's (signed in, ``admin_view``); a widget needs its own permission, and a person only ever
arranges their own dashboard with the widgets they may see.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from django import forms
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.cache import patch_cache_control
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _
from django.views import View
from django.views.decorators.http import condition

from ..containers import container_of, invalid, saved
from ..htmx import add_trigger, is_htmx
from ..views import UIPage, check
from . import layouts
from .filters import DashboardFilters
from .fragments import fragment_for
from .registry import HEIGHTS, SIZES, height_name, known, permitted, registered

if TYPE_CHECKING:
    from collections.abc import Iterable

    from django.http import HttpRequest
    from django.utils.functional import Promise

    from .registry import Widget

FRAGMENT_MAX_AGE = 30  # seconds the browser keeps a widget before it asks again (then usually a 304)
FIRST_LOADS = 6  # widgets that load with the page; the rest as they scroll into view
CHANGED_EVENT = "ui-dashboard-changed"  # HX-Trigger after an htmx Apply: the grid loads again
GRID_ID = "dashboard-grid"  # the grid's id and partial (grid.html): what the catalogue's Apply loads again


@dataclass(frozen=True)
class Cell:
    widget: Widget
    url: str  # its fragment, with the toolbar's filters when it follows them
    span: int  # its width in the grid's 6 columns: the person's size for it, else the widget's
    rows: int  # its height in the grid's rows, the same way


@dataclass(frozen=True)
class Board:
    """What ui/dashboard/overview.html draws: the toolbar's filters and the person's widgets in their order."""

    page: str
    title: str | Promise
    filters: DashboardFilters
    cells: list[Cell]
    show_filters: bool
    can_add: bool
    catalogue_url: str
    layout_url: str
    here: str  # the page's own address, where the catalogue's Apply comes back to
    extra_chips: tuple[dict[str, Any], ...] = ()  # the page's own chips, after the toolbar's (a chip may name its template)

    @property
    def first_loads(self) -> int:
        return FIRST_LOADS

    @property
    def chips(self) -> list[dict[str, Any]]:
        return [*self.filters.chips(), *self.extra_chips]

    @property
    def sizes(self) -> list[tuple[int, Any]]:
        """A card's size menu, its widths: (span, name) of each size (registry.SIZES)."""
        return list(SIZES.items())

    @property
    def heights(self) -> list[tuple[int, str]]:
        """A card's size menu, its heights: (rows, name) of each (registry.HEIGHTS)."""
        return [(rows, height_name(rows)) for rows in HEIGHTS]


def _size(widget: Widget, chosen: layouts.Size | None) -> tuple[int, int]:
    """(span, rows) of a card: what the person chose, else the widget's own."""
    span, rows = chosen or (None, None)
    return span or widget.span, rows or widget.rows


def widget_url(page: str, widget: Widget, filters: DashboardFilters) -> str:
    url = reverse("admin:ui_dashboard_widget", args=(page, widget.slug))
    if widget.filtered:
        return f"{url}?{filters.query()}"
    return f"{url}?{filters.extra_query()}" if filters.extra else url


def board(
    request: HttpRequest, page: str, *, title: str | Promise = "", show_filters: bool = True,
    chips: Iterable[dict[str, Any]] = (),
) -> Board:
    """The person's dashboard ``page`` for this request (no query: widgets load as fragments afterwards). ``chips``:
    the page's own, in the toolbar's row after its own (registry.register_dashboard_params keeps their values)."""
    widgets = permitted(request, page)
    filters = DashboardFilters(request.GET, page=page)
    slugs = layouts.arrangement(request, page, widgets)
    chosen = layouts.sizes(request, page)
    return Board(
        page=page,
        title=title or _("Your overview"),
        filters=filters,
        cells=[
            Cell(widgets[slug], widget_url(page, widgets[slug], filters), *_size(widgets[slug], chosen.get(slug)))
            for slug in slugs
        ],
        show_filters=show_filters,
        can_add=bool(widgets),
        catalogue_url=reverse("admin:ui_dashboard_catalogue", args=(page,)),
        layout_url=reverse("admin:ui_dashboard_layout", args=(page,)),
        here=request.get_full_path(),
        extra_chips=tuple(chips),
    )


class DashboardPage(UIPage):
    """A page whose content is a dashboard: set ``dashboard`` (the key its widgets register under) and the page's
    ``title`` / ``permission``. Its own template can put other things around ``{% include
    "ui/dashboard/overview.html" %}`` (a "Today" strip above it), and defines the grid's partial beside it, which the
    catalogue's Apply loads again alone (ui/dashboard/page.html does the same):

        {% partialdef dashboard-grid %}{% include "ui/dashboard/grid.html" %}{% endpartialdef %}
    """

    dashboard: ClassVar[str] = "home"
    dashboard_title: ClassVar[str | Promise] = ""  # the section's heading, default "Your overview"
    show_filters: ClassVar[bool] = True  # the toolbar's Date range, interval and Compare chips
    template_name = "ui/dashboard/page.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["dashboard"] = board(
            self.request, self.dashboard, title=self.dashboard_title, show_filters=self.show_filters
        )
        return context


def safe_next(request: HttpRequest, default: str = "") -> str:
    """Where to go back to (``next``, this site only), else ``default`` or the admin's start page."""
    target = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return target
    return default or reverse("admin:index")


def widget_or_404(page: str, slug: str) -> Widget:
    found = next((widget for widget in registered(page) if widget.slug == slug), None)
    if found is None:
        raise Http404
    return found


def _widget_etag(request: HttpRequest, page: str, slug: str) -> str:
    return fragment_for(request, widget_or_404(page, slug)).etag()


def _widget_last_modified(request: HttpRequest, page: str, slug: str) -> Any:
    return fragment_for(request, widget_or_404(page, slug)).last_modified()


def _check_widget(request: HttpRequest, page: str, slug: str) -> Widget:
    """The widget, or 404 (unknown) / 403 (not for this person), before its ETag computes anything."""
    widget = widget_or_404(page, slug)
    check(request, widget.permission)
    return widget


class WidgetView(UIPage):
    """One widget: htmx gets the card alone; opened directly (no JavaScript, a new tab) it is a page of its own."""

    title = _("Widget")
    permission = None  # each widget checks its own, before anything is computed
    template_name = "ui/dashboard/widget_page.html"

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        self.widget = _check_widget(request, kwargs["page"], kwargs["slug"])
        if request.method not in ("GET", "HEAD"):
            return self.http_method_not_allowed(request, *args, **kwargs)
        conditional = condition(etag_func=_widget_etag, last_modified_func=_widget_last_modified)
        return conditional(super().dispatch)(request, *args, **kwargs)

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        response = super().get(request, *args, **kwargs)
        patch_cache_control(response, private=True, max_age=FRAGMENT_MAX_AGE)
        return response

    def get_title(self) -> Any:
        return self.widget.title

    def get_template_names(self) -> list[str]:
        return ["ui/dashboard/widget.html"] if is_htmx(self.request) else [self.template_name]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        fragment = fragment_for(self.request, self.widget)
        if is_htmx(self.request):  # the card alone: no page around it, no sidebar to build
            return {"view": self, "request": self.request, **fragment.context()}
        context = super().get_context_data(**kwargs)
        context.update(fragment.context(), back=safe_next(self.request))
        return context


class LayoutForm(forms.Form):
    """The person's new arrangement: ``arrange`` keeps exactly these widgets in this order (Edit: a card moved or
    removed); ``choose`` applies the catalogue's ticks (kept ones stay in place, new ones go last)."""

    mode = forms.ChoiceField(choices=[("arrange", "arrange"), ("choose", "choose")])
    widgets = forms.MultipleChoiceField(required=False)

    def __init__(self, *args: Any, slugs: list[str], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["widgets"].choices = [(slug, slug) for slug in slugs]


class SizeForm(forms.Form):
    """One card's new size (Edit: its size menu, or its edges dragged): a card on the person's dashboard, a span of
    registry.SIZES and a height of registry.HEIGHTS."""

    widget = forms.ChoiceField()
    span = forms.TypedChoiceField(coerce=int, choices=[(span, span) for span in SIZES])
    rows = forms.TypedChoiceField(coerce=int, choices=[(rows, rows) for rows in HEIGHTS])

    def __init__(self, *args: Any, shown: list[str], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["widget"].choices = [(slug, slug) for slug in shown]


class CatalogueView(UIPage):
    """"Add charts": every widget of the dashboard the person may see, grouped, each a live preview with a tick;
    Apply posts the ticks to LayoutView. A container (the large dialog "+ Add" opens: ui/containers.py) gets its
    frame; without JavaScript it is a page with a form."""

    title = _("Add charts")
    permission = None
    template_name = "ui/dashboard/catalogue_page.html"

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if not known(kwargs["page"]):
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def get_template_names(self) -> list[str]:
        return [CATALOGUE_TEMPLATE] if container_of(self.request) else [self.template_name]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        if container_of(self.request):
            return {"view": self, "request": self.request, **catalogue(self.request, self.kwargs["page"])}
        context = super().get_context_data(**kwargs)
        context.update(catalogue(self.request, self.kwargs["page"]))
        return context


CATALOGUE_TEMPLATE = "ui/dashboard/catalogue.html"


def catalogue(request: HttpRequest, page: str, chosen: Iterable[str] | None = None) -> dict[str, Any]:
    """The catalogue's context: the permitted widgets grouped, each ticked when it is on the dashboard (or in
    ``chosen``: the ticks a refused Apply sent)."""
    widgets = permitted(request, page)
    ticked = set(layouts.arrangement(request, page, widgets) if chosen is None else chosen)
    filters = DashboardFilters(request.GET, page=page)
    groups: dict[str, dict[str, Any]] = {}
    for widget in widgets.values():
        group = groups.setdefault(str(widget.group), {"title": widget.group, "items": []})
        group["items"].append({"widget": widget, "url": widget_url(page, widget, filters), "chosen": widget.slug in ticked})
    return {
        "groups": list(groups.values()),
        "layout_url": reverse("admin:ui_dashboard_layout", args=(page,)),
        "next": safe_next(request),
        "container": bool(container_of(request)),
    }


class LayoutView(View):
    """POST: keep the person's arrangement (LayoutForm), or with ``mode=resize`` one card's size (SizeForm: 204, 400
    for a card that isn't on their dashboard or a size there is none of). From the catalogue's container:
    ``saved("dashboard-grid")`` (it closes, the grid loads again), or the catalogue again with the error (422); edit
    mode's htmx: 204; a form goes back to ``next``. Only ever the signed-in person's own layout."""

    http_method_names = ["post"]

    def post(self, request: HttpRequest, page: str) -> HttpResponse:
        check(request, None)
        if not known(page):
            raise Http404
        widgets = permitted(request, page)
        if request.POST.get("mode") == "resize":
            return self.resize(request, page, widgets)
        form = LayoutForm(request.POST, slugs=list(widgets))
        if not form.is_valid():
            if container_of(request):
                context = catalogue(request, page, chosen=request.POST.getlist("widgets"))
                context["errors"] = [_("Choose from the charts listed.")]
                return invalid(TemplateResponse(request, CATALOGUE_TEMPLATE, context).render())
            return HttpResponse(status=400)
        chosen = form.cleaned_data["widgets"]
        if form.cleaned_data["mode"] == "choose":
            chosen = layouts.choose(layouts.arrangement(request, page, widgets), chosen)
        layouts.save(request.user, page, chosen)
        if container_of(request):
            return saved(GRID_ID)
        if not is_htmx(request):
            return HttpResponseRedirect(safe_next(request))
        response = HttpResponse(status=204)
        if form.cleaned_data["mode"] == "choose":
            add_trigger(response, CHANGED_EVENT, {"page": page})
        return response

    def resize(self, request: HttpRequest, page: str, widgets: dict[str, Widget]) -> HttpResponse:
        shown = layouts.arrangement(request, page, widgets)
        form = SizeForm(request.POST, shown=shown)
        if not form.is_valid():
            return HttpResponse(status=400)
        data = form.cleaned_data
        layouts.resize(request.user, page, data["widget"], data["span"], data["rows"], shown)
        return HttpResponse(status=204) if is_htmx(request) else HttpResponseRedirect(safe_next(request))
