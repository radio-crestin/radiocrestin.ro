"""List pages on Django's ChangeList (ui/model_admin.py; themes/dashboard/DESIGN_SYSTEM.md §8 List, §10): the
theme's list page for every ModelAdmin unless `ui_list = False`.

Django keeps doing the work (search_fields, list_filter, ordering, actions,
permissions, site scoping through the admin's queryset); the theme adds, as in
Stripe's dashboard: the page header (Export and Import as icon buttons, the add
button with `N`), saved views as tabs (ui/list_views.py: the admin's
`ui_quick_filters` / `ui_views` and the person's own, "+ Save as", drag to
reorder; count cards with `ui_view_counts`), a toolbar (instant search, one
"Filter" button whose popover drills into each list filter: ui/filters/,
"Table settings"), the applied filters as pills, the theme's table
(ui/table.py), a floating bar while rows are ticked, "Viewing 1–20 of 844
results" with Previous / Next, an optional quick look (`?look=<pk>`), and empty
states that say what to do. Every state is in the URL; the results are a
partial (`ui-results`; the tabs, the Filter button and the pills come along
out of band), so search, views, filters, sorting and paging swap only the
results.
"""

from __future__ import annotations

import hashlib
import time
from urllib.parse import parse_qsl
from typing import TYPE_CHECKING, Any, ClassVar

from django.contrib.admin.utils import unquote
from django.contrib.admin.views.main import PAGE_VAR, ChangeList
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.urls import NoReverseMatch, reverse
from django.utils.safestring import mark_safe
from django.utils import timezone
from django.utils.text import capfirst
from django.utils.translation import gettext as _
from unfold.admin.base import checkbox as _unfold_checkbox
from unfold.decorators import display
from unfold.paginator import InfinitePaginator

from . import list_views, policy
from . import containers
from .containers import ContainerChangeListMixin
from .htmx import is_htmx
from .numbers import plain_number
from .pages import Action, MenuItem, PageHeader

if TYPE_CHECKING:
    from collections.abc import Sequence

    from django import forms
    from django.db.models import Model, QuerySet
    from django.http import HttpRequest, HttpResponse
    from django.utils.functional import Promise
    from django.utils.safestring import SafeString

    from .pages import QuickFilter

PER_VAR, VIEW_VAR, LOOK_VAR = "per", "view", "look"
UI_PARAMS = (PER_VAR, VIEW_VAR, LOOK_VAR)
# ChangeList(request, model, list_display, list_display_links, list_filter,
# date_hierarchy, search_fields, list_select_related, list_per_page, ...,
# model_admin, ...): the positions of the two we read.
PER_PAGE_ARG, ADMIN_ARG = 7, 10
# Rows per page offered in "Edit columns" (the admin's list_per_page joins them).
PER_PAGE_CHOICES = (20, 50, 100)
# Counting the saved views takes longer than this (seconds): the counts are kept for `ui_count_cache` seconds.
SLOW_COUNT_SECONDS = 0.1


def _ui_cache() -> Any:
    """settings.SUPERAPP_UI_CACHE ("default" unless the project names another of its CACHES)."""
    from django.conf import settings  # noqa: PLC0415
    from django.core.cache import caches  # noqa: PLC0415

    return caches[getattr(settings, "SUPERAPP_UI_CACHE", "default")]


def _search_label(model: Any, lookup: str) -> str:
    """A search_fields entry in words ("customer__email" -> "email"); "" when it names no field."""
    from django.core.exceptions import FieldDoesNotExist  # noqa: PLC0415

    opts, label = model._meta, ""
    for part in lookup.lstrip("^=@").split("__"):
        try:
            found = opts.get_field(part)
        except FieldDoesNotExist:
            break
        label = str(getattr(found, "verbose_name", part))
        if not found.is_relation or found.related_model is None:
            break
        opts = found.related_model._meta
    return label.lower() if label[:1].isupper() and not label[1:2].isupper() else label


def _q(quick: QuickFilter) -> Any:
    """A tab's condition: a Q, or a callable that makes one (for "now")."""
    return quick.q() if callable(quick.q) else quick.q


def per_page_choices(model_admin: Any) -> list[int]:
    """Rows per page a list offers: the admin's `ui_per_page_choices` and its own list_per_page."""
    choices = set(getattr(model_admin, "ui_per_page_choices", PER_PAGE_CHOICES) or PER_PAGE_CHOICES)
    return sorted(choices | {int(getattr(model_admin, "list_per_page", 100))})


class UIChangeList(ContainerChangeListMixin, ChangeList):
    """Django's ChangeList plus the theme's URL state: rows per page
    (`per`), the saved view (`view`) and the quick look (`look`); the open drawer (`drawer`) is ignored
    (ui/containers.py ContainerChangeListMixin)."""

    def __init__(self, request: HttpRequest, *args: Any, **kwargs: Any) -> None:
        # Django passes everything positionally (ModelAdmin.get_changelist_instance).
        model_admin = args[ADMIN_ARG] if len(args) > ADMIN_ARG else kwargs.get("model_admin")
        per = request.GET.get(PER_VAR, "")
        number = plain_number(per)
        self.ui_per = number if number in per_page_choices(model_admin) else None
        if self.ui_per is not None:
            if len(args) > PER_PAGE_ARG:
                args = (*args[:PER_PAGE_ARG], self.ui_per, *args[PER_PAGE_ARG + 1 :])
            else:
                kwargs["list_per_page"] = self.ui_per
        quick = list(getattr(model_admin, "ui_quick_filters", ()) or ())
        # No tab asked for: the list's default tab (e.g. "Open"), if it has one. A saved view of the person's keeps
        # the quick filter it was saved from (ui/list_views.py).
        wanted = request.GET.get(VIEW_VAR, "") or getattr(model_admin, "ui_default_view", "")
        self.ui_saved = list_views.saved_view(request, model_admin, wanted)
        base = self.ui_saved.base if self.ui_saved is not None else wanted
        self.ui_view: QuickFilter | None = next((f for f in quick if f.id == base), None)
        self.ui_base_queryset: QuerySet[Any] | None = None
        self.ui_extra_lookups: list[str] = []
        self.request = request
        super().__init__(request, *args, **kwargs)

    def apply_select_related(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        """The admin's `list_select_related` as Django reads it; without one, every foreign key the table shows is
        joined, the nullable ones too (Django's default joins only the non-null ones: a query per row for each
        other one)."""
        if self.list_select_related is False:
            names = [name for name in self.list_display if isinstance(name, str) and self._is_foreign_key(name)]
            return qs.select_related(*names) if names else qs
        return super().apply_select_related(qs)

    def _is_foreign_key(self, name: str) -> bool:
        from django.core.exceptions import FieldDoesNotExist  # noqa: PLC0415

        try:
            found = self.lookup_opts.get_field(name)
        except FieldDoesNotExist:
            return False
        return bool(found.many_to_one or found.one_to_one) and found.concrete

    def get_filters_params(self, params: Any = None) -> Any:
        found = super().get_filters_params(params)
        for name in UI_PARAMS:
            found.pop(name, None)
        return found

    def get_filters(self, request: HttpRequest) -> Any:
        """Django's filters; the lookups it accepted that no filter covers (`?customer__id__exact=12` from a "View
        all" link) are kept to show as chips (ui/lookup_chips.py)."""
        found = super().get_filters(request)
        self.ui_extra_lookups = [str(key) for key in found[2] if key in self.params]
        return found

    def get_queryset(self, request: HttpRequest, exclude_parameters: Any = None) -> QuerySet[Any]:
        queryset: QuerySet[Any] = super().get_queryset(request, exclude_parameters)
        if exclude_parameters is None:
            self.ui_base_queryset = queryset
        apart = getattr(self.model_admin, "ui_apart_q", None)
        if apart is not None and not (self.ui_view is not None and self.ui_view.apart):
            queryset = queryset.exclude(apart)
        if self.ui_view is not None and self.ui_view.q is not None:
            queryset = queryset.filter(_q(self.ui_view))
        return queryset

    # ---------------------------------------------------------------- saved views
    def ui_tabs(self) -> list[list_views.Tab]:
        """The saved views as tabs (ui/list_views.py), the current one marked; with `ui_view_counts`, "All" and the
        quick filters carry their counts (one query a page)."""
        known: list[list_views.Tab] | None = getattr(self, "_ui_tabs", None)
        if known is None:
            known = self._ui_tabs = self._build_tabs()
        return known

    ui_views = ui_tabs

    def _build_tabs(self) -> list[list_views.Tab]:
        admin = self.model_admin
        quick: Sequence[QuickFilter] = getattr(admin, "ui_quick_filters", ()) or ()
        default = getattr(admin, "ui_default_view", "")
        all_href = "?view=all" if default else "?"
        own_views = list_views.admin_views(admin)
        tabs: list[list_views.Tab] = []
        all_tab = getattr(admin, "ui_all_tab", True)
        if all_tab and not any(view.key == "" for view in own_views):
            tabs.append(list_views.Tab("", _("All"), all_href))
        tabs += [list_views.Tab(f.id, str(f.label), list_views.href((), f.id), more=f.more) for f in quick]
        tabs += [
            list_views.Tab(view.key, view.label, list_views.href(view.params, view.key) if view.key else all_href,
                           params=view.params, more=view.more)
            for view in own_views
        ]  # fmt: skip
        for view in list_views.saved_views(self.request, admin):
            params = list_views.state(parse_qsl(view.query))
            tabs.append(list_views.Tab(f"s{view.pk}", view.name, list_views.href(params, f"s{view.pk}"), params=params,
                                       own=True, pk=view.pk, base=view.base))  # fmt: skip
        if all_tab == "last" and tabs and tabs[0].key == "":
            tabs.insert(len(quick), tabs.pop(0))  # the list's own tabs first (Approvals: "Waiting for you")
        self._mark_current(tabs, default)
        if getattr(admin, "ui_view_counts", False) and quick:
            counts = self._counts(quick)
            numbers = {"": counts["ui_all"]} | {f.id: counts[f"ui_{index}"] for index, f in enumerate(quick)}
            for tab in tabs:
                if not tab.own and not tab.params and tab.key in numbers:
                    tab.count = numbers[tab.key]
        return tabs

    def _mark_current(self, tabs: list[list_views.Tab], default: str) -> None:
        """The tab the URL names (`view`), else one whose parameters the URL has exactly, else "All"."""
        asked = self.request.GET.get(VIEW_VAR, "")
        wanted = "" if (asked or default) == "all" else (asked or default)
        current = next((tab for tab in tabs if tab.key == wanted), None)
        if current is None and not asked:
            now = list_views.state(self.request.GET)
            current = next((tab for tab in tabs if tab.params and tab.params == now), None)
            current = current or next((tab for tab in tabs if tab.key == ""), None)
        if current is not None:
            current.current = True
            current.more = False

    def ui_current_tab(self) -> list_views.Tab | None:
        return next((tab for tab in self.ui_tabs() if tab.current), None)

    def ui_dirty(self) -> bool:
        """The search or filters differ from the current view's own: "+ Save as" can keep them."""
        current = self.ui_current_tab()
        now = list_views.state(self.request.GET)
        return bool(now) and (current is None or now != current.params)

    def _counts(self, quick: Sequence[QuickFilter]) -> dict[str, int]:
        """Every saved view's count in one query (conditional aggregation), over the rows the admin's queryset, the
        filters and the search leave. Kept in the cache for `ui_count_cache` seconds when counting took longer
        than SLOW_COUNT_SECONDS (a big table: paging through it doesn't count it again), under a key made from
        that scoped query itself (`_counts_key`)."""
        base = (self.ui_base_queryset if self.ui_base_queryset is not None else self.queryset).order_by()
        apart = getattr(self.model_admin, "ui_apart_q", None)
        kept = ~apart if apart is not None else Q()
        aggregates = {"ui_all": Count("pk", filter=kept)} | {
            f"ui_{index}": Count("pk", filter=_q(f) if f.apart else kept & (_q(f) or Q()))
            for index, f in enumerate(quick)
        }
        timeout = int(getattr(self.model_admin, "ui_count_cache", 0) or 0)
        key = self._counts_key(base, aggregates) if timeout else None
        store = _ui_cache()
        if key is not None:
            cached = store.get(key)
            if cached is not None:
                return cached
        started = time.monotonic()
        counts: dict[str, int] = base.aggregate(**aggregates)
        if key is not None and time.monotonic() - started >= SLOW_COUNT_SECONDS:
            store.set(key, counts, timeout)
        return counts

    def _counts_key(self, base: QuerySet[Any], aggregates: dict[str, Any]) -> str | None:
        """The counts' cache key: the site, the model and the person for reading, and a digest of the scoped
        query's SQL and parameters with the views' conditions, so whatever scopes the rows (the admin's
        get_queryset per tenant or permission, the filters, the search) makes another key. None (no caching)
        when the query has no SQL (an empty result)."""
        from django.core.exceptions import EmptyResultSet  # noqa: PLC0415

        try:
            sql, params = base.query.sql_with_params()
        except EmptyResultSet:
            return None
        scope = repr((sql, [repr(param) for param in params], sorted((k, repr(v)) for k, v in aggregates.items())))
        digest = hashlib.sha256(scope.encode()).hexdigest()
        user = getattr(getattr(self, "request", None), "user", None)
        site = getattr(getattr(self.model_admin, "admin_site", None), "name", "admin")
        return f"ui-counts:{site}:{self.opts.label_lower}:{getattr(user, 'pk', '')}:{digest}"

    def ui_filtered(self) -> bool:
        """Narrowed by the person (filters, search, a view other than the
        default one): an empty result then says "No results"."""
        default = getattr(self.model_admin, "ui_default_view", "")
        tab = self.ui_view is not None and self.ui_view.id != default
        return bool(self.has_active_filters or self.ui_extra_lookups or self.query or tab or self.ui_saved is not None)

    def ui_any_rows(self) -> bool:
        """The list has rows to narrow (this view, a filter or another view shows some): its tools show. A list
        with no rows at all shows only its empty state and the add action."""
        if self.result_count or self.ui_filtered() or self.ui_view is not None:
            return True
        return any(tab.count for tab in self.ui_tabs())

    # ---------------------------------------------------------------- filters
    def ui_filters(self) -> list[Any]:
        """Each list filter as the Filter popover shows it (ui/filters/popover.py), built once."""
        from .filters import popover  # noqa: PLC0415

        known: list[Any] | None = getattr(self, "_ui_filters", None)
        if known is None:
            known = self._ui_filters = popover.fields(self)
        return known

    def ui_pills(self) -> list[Any]:
        """What is applied, as pills above the table: the lookups no filter covers, then the filters in use."""
        from .filters import popover  # noqa: PLC0415

        known: list[Any] | None = getattr(self, "_ui_pills", None)
        if known is None:
            known = self._ui_pills = popover.pills(self, self.ui_filters())
        return known

    def ui_clear_filters(self) -> str:
        """"Clear all": the current view as it was saved (no search, no other filters)."""
        current = self.ui_current_tab()
        return current.href if current is not None else "?"

    # ---------------------------------------------------------------- table and pages
    def ui_table(self) -> Any:
        """The theme's table of this page (ui/table.py), built once."""
        from . import table  # noqa: PLC0415

        known = getattr(self, "_ui_table", None)
        if known is None:
            known = self._ui_table = table.build(self)
        return known

    def ui_pages(self) -> list[int | str]:
        if self.paginator.num_pages <= 1:
            return []
        return list(self.paginator.get_elided_page_range(self.page_num, on_each_side=2, on_ends=1))

    # Unfold's InfinitePaginator counts nothing (its count is a sentinel): set by get_results while a full page leaves
    # the total unknown.
    ui_uncounted = False

    def get_results(self, request: HttpRequest) -> None:
        super().get_results(request)
        if isinstance(self.paginator, InfinitePaginator):
            # A page that isn't full tells the true total (0 for an empty list: its empty state); a full one doesn't.
            self.ui_uncounted = len(self.result_list) >= self.list_per_page
            if not self.ui_uncounted:
                self.result_count = (self.page_num - 1) * self.list_per_page + len(self.result_list)

    def ui_range(self) -> tuple[int, int]:
        start = (self.page_num - 1) * self.list_per_page + 1 if self.result_count else 0
        return start, min(self.result_count, self.page_num * self.list_per_page)

    def ui_pager(self) -> dict[str, Any]:
        """"Viewing 1–20 of 844 results" (just "1–20" when the total isn't counted) and the Previous / Next links
        ("" at the ends)."""
        start, end = self.ui_range()
        if isinstance(self.paginator, InfinitePaginator):
            last = self.page_num + 1 if self.ui_uncounted else self.page_num
        else:
            last = self.paginator.num_pages
        return {
            "start": start,
            "end": end,
            "total": None if self.ui_uncounted else self.result_count,
            "previous": self.get_query_string({PAGE_VAR: self.page_num - 1}, remove=[LOOK_VAR]) if self.page_num > 1 else "",
            "next": self.get_query_string({PAGE_VAR: self.page_num + 1}, remove=[LOOK_VAR]) if self.page_num < last else "",
        }


class UIChangeListMixin:
    """Mix into a ModelAdmin (SuperAppModelAdmin does): the theme's list page, unless `ui_list = False` or the
    admin needs Unfold's own (ui/policy.py).

    ui_summary            one plain sentence under the title (or get_ui_summary)
    ui_title              the list's title when it isn't the model's plural (default: capfirst(verbose_name_plural))
    ui_section            (title, ("app_label.model_name", ...)): lists shown as one section, Stripe's Transactions
                          ("Payments | Payouts"): the section's title, then a tab per list the person may view, the
                          current one underlined (get_ui_section); set it on each member's admin
    ui_quick_filters      [QuickFilter(id, label, q=Q(...))]: saved views whose condition is Python (tabs)
    ui_views              [(label, {lookup: value})]: saved views as plain query parameters; one without any is
                          "All"; a third item {"key": "paid", "more": True} names it in links / keeps it
                          under "⋯" (ui/list_views.py)
    ui_view_counts        False: tabs without counts (Stripe); True: count cards for "All" and the quick filters
                          (one query), a review queue's look
    ui_count_cache        seconds the cards' counts are kept when counting is slow (30; 0: never)
    ui_filters            True: list_filter's bare names (and Django's Date / Choices / Boolean / Related filters)
                          get the theme's filters (ui/filters/); False keeps Django's, still in the popover
    ui_export_date_field  the date the Export dialog's "Date range" filters by (default: the first date in
                          list_filter, else date_hierarchy; "" for none)
    ui_add_label          the add button's words ("Add order")
    ui_empty_text         the empty list's one line under "No orders yet." (when rows appear)
    ui_quick_look         a template for the quick look (context: obj, model_admin)
    ui_danger_actions     names of bulk actions shown in red, after a separator
    ui_per_page_choices   rows per page in "Table settings" (20, 50, 100; list_per_page joins them)
    ui_row_link           rows open the record's page (True)
    ui_row_menu           every row ends with its "…" menu (True)
    ui_row_edit           a hovered row offers "Edit" (its record's change view, in a drawer where the theme has
                          one) to whoever may change it (True)
    ui_status_column      the list_display column that is the record's status (on a phone card and the
                          record's header); None: the first @display(label=...) column
    ui_status_icons       False: the status badge is the word alone (Stripe's current look); True: an icon after
                          it by tone (✓ ⨯ ⏱ !); {value: icon or ""}: chosen per value (ui/status.py)
    ui_live               seconds: the rows refresh themselves (not while rows are ticked)
    ui_default_view       the view shown when none is asked for (its id); "All" is ?view=all
    ui_all_tab            show the "All" tab (True); "last": after the quick filters
    ui_apart_q            rows only their own view (QuickFilter(apart=True)) shows, e.g.
                          archived orders: "All" and the other views leave them out
    get_ui_footer         a note under the table (e.g. what the list leaves out)
    get_ui_menu           entries for the header's "…" menu
    get_ui_actions        more header buttons, left of the add button
    get_ui_callout        a notice above the table with its one fix ("dismiss": a key to let people hide it)
    ui_exchange_dialogs   False: Import and Export open django-import-export's pages
    """

    ui_list: ClassVar[bool | None] = None  # None: the theme's list unless the admin needs Unfold's (ui/policy.py)
    ui_summary: ClassVar[str | Promise | None] = None
    # The list's title when it isn't the model's plural (the sidebar's word for it: "Invitations" for invites).
    ui_title: ClassVar[str | Promise | None] = None
    ui_section: ClassVar[tuple[str | Promise, tuple[str, ...]] | None] = None
    ui_quick_filters: ClassVar[Sequence[QuickFilter]] = ()
    ui_views: ClassVar[Sequence[tuple[Any, ...]]] = ()
    ui_view_counts: ClassVar[bool] = False
    ui_count_cache: ClassVar[int] = 30
    ui_filters: ClassVar[bool] = True
    ui_export_date_field: ClassVar[str | None] = None
    ui_row_edit: ClassVar[bool] = True
    ui_status_icons: ClassVar[bool | dict[str, str]] = False
    ui_add_label: ClassVar[str | Promise | None] = None
    ui_empty_text: ClassVar[str | Promise | None] = None
    ui_quick_look: ClassVar[str | None] = None
    ui_danger_actions: ClassVar[frozenset[str]] = frozenset()
    ui_per_page_choices: ClassVar[tuple[int, ...]] = PER_PAGE_CHOICES
    ui_row_link: ClassVar[bool] = True
    ui_row_menu: ClassVar[bool] = True
    ui_status_column: ClassVar[str | None] = None
    ui_live: ClassVar[int | None] = None
    ui_default_view: ClassVar[str] = ""
    ui_apart_q: ClassVar[Q | None] = None
    ui_all_tab: ClassVar[bool | str] = True
    # Lists can be swapped in by boosted navigation (no load-time widgets).
    ui_boost: ClassVar[bool] = True
    # Import and export open in dialogs over the list, each step a page when opened directly (ui/data_exchange.py).
    # None: on with the theme's list unless the admin has an import or export template of its own (ui/policy.py).
    ui_exchange_dialogs: bool | None = None
    # The theme's list says "Viewing 1–20 of 844 results" only: Django's second count (the unfiltered total) is
    # never shown, so it isn't run.
    show_full_result_count = False

    model: type[Model]
    opts: Any

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.ui_list is None:
            self.ui_list = policy.wants_list(self)
        if self.ui_list:
            self.change_list_template = "ui/admin/change_list.html"
            self.list_filter_sheet = True
        elif not policy.own(self, "ui_boost"):
            # Unfold's own list page loads fully: its filters and widgets bring scripts.
            self.ui_boost = False
        if self.ui_exchange_dialogs is None:
            self.ui_exchange_dialogs = policy.wants_exchange(self)
        if self.ui_exchange_dialogs:
            self.import_template_name = "ui/admin/import.html"
            self.export_template_name = "ui/admin/export.html"

    def get_object(self, request: HttpRequest, object_id: str, from_field: Any = None) -> Any:
        """A list's rows are known already: each row's "…" menu checks its
        actions' permissions per object, which would fetch every row again
        (ui_row_menu puts the rows here while the list is drawn)."""
        known = getattr(request, "_ui_objects", None)
        key = (self.model, str(object_id), from_field)
        if known is not None and key in known:
            return known[key]
        found = super().get_object(request, object_id, from_field)  # type: ignore[misc]
        if found is not None and request.method in ("GET", "HEAD"):
            # A page asks more than once (admin_confirm's changeform_view, then Django's): one read per GET; a POST
            # reads again, after its save locked the row (ui/model_admin.py).
            if known is None:
                known = request._ui_objects = {}  # type: ignore[attr-defined]
            known[key] = found
        return found

    def get_changelist_instance(self, request: HttpRequest) -> Any:
        """The change list keeps its request: each row's "…" menu (ui_row_menu)
        filters the row actions by it."""
        cl = super().get_changelist_instance(request)  # type: ignore[misc]
        cl.request = request
        return cl

    def get_changelist(self, request: HttpRequest, **kwargs: Any) -> type[ChangeList]:
        if self.ui_list:
            return UIChangeList
        return super().get_changelist(request, **kwargs)  # type: ignore[misc, no-any-return]

    def get_list_filter(self, request: HttpRequest) -> Sequence[Any]:
        """list_filter with the theme's filters (ui/filters/fields.py `upgrade`) on the theme's list."""
        found = super().get_list_filter(request)  # type: ignore[misc]
        if not (self.ui_list and self.ui_filters):
            return found  # type: ignore[no-any-return]
        from .filters.fields import upgrade  # noqa: PLC0415

        return [upgrade(self.model, entry) for entry in found]

    def get_empty_value_display(self) -> Any:
        """An empty cell shows "—" (Stripe), unless the admin or its site chose otherwise than Django's "-"."""
        from django.utils.safestring import mark_safe  # noqa: PLC0415

        value = super().get_empty_value_display()  # type: ignore[misc]
        return mark_safe("—") if str(value) == "-" else value

    def get_ui_export_date_field(self, request: HttpRequest) -> str:
        """The date the Export dialog's "Date range" filters by: `ui_export_date_field`, else the first date field in
        list_filter, else date_hierarchy; "" for none."""
        from django.contrib.admin.utils import get_fields_from_path  # noqa: PLC0415
        from django.db import models  # noqa: PLC0415

        if self.ui_export_date_field is not None:
            return self.ui_export_date_field
        names = [entry[0] if isinstance(entry, list | tuple) else entry for entry in super().get_list_filter(request)]  # type: ignore[misc]
        for name in [*names, getattr(self, "date_hierarchy", None)]:
            if not isinstance(name, str):
                continue
            try:
                found = get_fields_from_path(self.model, name)[-1]
            except Exception:  # noqa: BLE001 - not a field path: not a date
                continue
            if isinstance(found, models.DateField):
                return name
        return ""

    # Each row's checkbox in a 24 px target (WCAG 2.5.8); the
    # header's "select all" box is Unfold's own, its label is sized by CSS.
    @display(description=mark_safe(_unfold_checkbox.render("action_toggle_all", 1)))  # type: ignore[untyped-decorator]  # noqa: S308
    def action_checkbox(self, obj: Model) -> SafeString:
        from django.contrib.admin import helpers  # noqa: PLC0415
        from django.utils.html import format_html  # noqa: PLC0415

        box = _unfold_checkbox.render(helpers.ACTION_CHECKBOX_NAME, str(obj.pk))
        return format_html('<label class="el-hit">{}</label>', box)

    # The quick look button, for list_display: "ui_look".
    @display(description="")  # type: ignore[untyped-decorator]
    def ui_look(self, obj: Model) -> SafeString:
        from django.template.loader import render_to_string  # noqa: PLC0415
        from django.utils.safestring import mark_safe  # noqa: PLC0415

        return mark_safe(render_to_string("ui/admin/look_button.html", {"obj": obj}))  # noqa: S308

    def get_ui_summary(self, request: HttpRequest, cl: ChangeList) -> str | Promise | None:
        return self.ui_summary

    def get_ui_footer(self, request: HttpRequest) -> str | SafeString:
        """A short note under the table, right of the result count."""
        return ""

    def get_ui_section(self, request: HttpRequest) -> dict[str, Any] | None:
        """The list's section (`ui_section`): {"title", "tabs": [{"label", "href", "current"}]}, a tab for each member
        list registered on this site that the person may view; None without a section or with fewer than two tabs."""
        from django.apps import apps  # noqa: PLC0415

        if not self.ui_section:
            return None
        title, members = self.ui_section
        site = self.admin_site  # type: ignore[attr-defined]
        tabs = []
        for label in members:
            try:
                model = apps.get_model(label)
            except (LookupError, ValueError):
                continue
            admin = site._registry.get(model)
            if admin is None or not admin.has_view_permission(request):
                continue
            try:
                href = reverse(f"{site.name}:{model._meta.app_label}_{model._meta.model_name}_changelist")
            except NoReverseMatch:
                continue
            tabs.append({"label": capfirst(model._meta.verbose_name_plural), "href": href, "current": model is self.model})  # type: ignore[attr-defined]
        return {"title": title, "tabs": tabs} if len(tabs) > 1 else None

    def get_ui_callout(self, request: HttpRequest) -> dict[str, Any] | None:
        """A notice above the table (one condition, one fix): {"tone", "icon", "heading", "text", "action": Action
        or None, "dismiss": a key (optional) under which × hides it for the person's next visits too}."""
        return None

    def get_ui_search_placeholder(self, request: HttpRequest) -> str:
        """The search field's words: "Search by name, email, etc." from the first search_fields' labels."""
        labels = []
        for lookup in list(self.get_search_fields(request))[:3]:  # type: ignore[attr-defined]
            label = _search_label(self.model, str(lookup))
            if label and label not in labels:
                labels.append(label)
        if not labels:
            return _("Search")
        shown = ", ".join(labels[:2])
        return _("Search by %(fields)s, etc.") % {"fields": shown} if len(labels) > 2 else _("Search by %(fields)s") % {"fields": shown}

    def get_ui_search_hint(self, request: HttpRequest) -> str:
        """What a search finds, for "No results": "ID, description, email or name"."""
        from django.utils.text import get_text_list  # noqa: PLC0415

        labels: list[str] = []
        for lookup in self.get_search_fields(request):  # type: ignore[attr-defined]
            label = _search_label(self.model, str(lookup))
            if label and label not in labels:
                labels.append(label)
        return str(get_text_list(labels, _("or"))) if labels else ""

    def get_ui_menu(self, request: HttpRequest) -> list[MenuItem]:
        """More entries for the "…" menu, before Import / Export."""
        return []

    def get_ui_actions(self, request: HttpRequest) -> list[Action]:
        """Buttons left of the add button (rarely needed)."""
        return []

    def _ui_url(self, name: str, *args: Any) -> str:
        site = getattr(getattr(self, "admin_site", None), "name", "admin")
        try:
            return reverse(f"{site}:{self.opts.app_label}_{self.opts.model_name}_{name}", args=args)
        except NoReverseMatch:
            return ""

    def _ui_add_action(self, request: HttpRequest) -> Action | None:
        """The page's primary action, "Add order" with its `N` key, opening the add dialog."""
        if not self.has_add_permission(request):  # type: ignore[attr-defined]
            return None
        label = self.ui_add_label or _("Add %(name)s") % {"name": self.opts.verbose_name}
        attrs = dict(getattr(self, "ui_add_attrs", dict)())  # the add dialog
        if "data-ui-drawer" in attrs or "data-ui-dialog" in attrs:
            attrs["data-ui-rows"] = containers.form_rows(self, request)  # its skeleton while it loads
        attrs["data-ui-primary"] = ""
        attrs["data-hotkey"] = "n"
        return Action(label, href=self._ui_url("add"), icon="plus", variant="primary", kbd="N", attrs=attrs)

    def _ui_exchange_items(self, request: HttpRequest) -> tuple[MenuItem | None, MenuItem | None]:
        """Import (a header icon button) and Export (in the toolbar; it covers this view: its search, filters and
        saved view), each for whoever may, in a dialog when the admin has them."""
        from .containers import opens  # noqa: PLC0415

        found: list[MenuItem | None] = [None, None]
        if getattr(self, "has_import_permission", lambda r: False)(request):
            url = self._ui_url("import")
            attrs = opens("dialog", "lg") if self.ui_exchange_dialogs else {}
            found[0] = MenuItem(_("Import"), href=url, icon="upload", attrs=attrs)
        if getattr(self, "has_export_permission", lambda r: False)(request):

            params = request.GET.copy()
            for name in (PAGE_VAR, LOOK_VAR):
                params.pop(name, None)
            url = self._ui_url("export") + (f"?{params.urlencode()}" if params else "")
            found[1] = MenuItem(_("Export"), href=url, icon="download", attrs=opens("dialog", "md") if self.ui_exchange_dialogs else {})
        return found[0], found[1]

    def _ui_bulk_actions(self, request: HttpRequest) -> list[dict[str, Any]]:
        """Django's admin actions for the bulk bar: label, and red for the destructive ones (last)."""
        actions = []
        for name, (_func, _name, description) in (self.get_actions(request) or {}).items():  # type: ignore[attr-defined]
            actions.append(
                {"name": name, "label": capfirst(str(description) % {
                    "verbose_name_plural": self.opts.verbose_name_plural,
                    "verbose_name": self.opts.verbose_name,
                }), "danger": name in self.ui_danger_actions or name == "delete_selected"}
            )  # fmt: skip
        actions.sort(key=lambda action: action["danger"])
        return actions

    def ui_list_context(self, request: HttpRequest, cl: UIChangeList) -> dict[str, Any]:
        look = None
        look_pk = request.GET.get(LOOK_VAR)
        if self.ui_quick_look and look_pk:
            try:
                look = self.get_queryset(request).filter(pk=look_pk).first()  # type: ignore[attr-defined]
            except (ValueError, ValidationError):
                look = None  # not a key of this table: no quick look
        import_item, export_item = self._ui_exchange_items(request)
        callout = self.get_ui_callout(request)
        if callout and callout.get("dismiss"):
            callout = {**callout, "dismissed": request.COOKIES.get(f"ui-dismissed-{callout['dismiss']}") == "1"}
        section = self.get_ui_section(request)
        return {
            "ui_page": PageHeader(
                title=section["title"] if section else self.ui_title or capfirst(self.opts.verbose_name_plural),
                summary=None if section else self.get_ui_summary(request, cl),  # Stripe: the tabs right under the title
                primary=self._ui_add_action(request),
                actions=self.get_ui_actions(request),
                live=self.ui_live,
            ),
            "ui_section": section,
            "ui_footer": self.get_ui_footer(request),
            "ui_callout": callout,
            "ui_live": self.ui_live,
            "ui_search_placeholder": self.get_ui_search_placeholder(request),
            "ui_search_hint": self.get_ui_search_hint(request),
            "ui_today": timezone.localdate().isoformat(),
            "ui_menu": list(self.get_ui_menu(request)),
            "ui_import": import_item,
            "ui_export": export_item,
            "ui_bulk_actions": self._ui_bulk_actions(request),
            "ui_empty_text": self.ui_empty_text,
            "ui_look_obj": look,
            "ui_look_template": self.ui_quick_look,
            "ui_per_choices": [
                {"n": n, "href": cl.get_query_string({PER_VAR: n}, remove=[PAGE_VAR]), "current": n == cl.list_per_page}
                for n in per_page_choices(self)
            ],
        }

    def changelist_view(self, request: HttpRequest, extra_context: dict[str, Any] | None = None) -> HttpResponse:
        if self.ui_list and request.method == "POST" and list_views.VIEW_FIELD in request.POST:
            return list_views.handle_post(request, self)
        if self.ui_list and request.method == "GET":
            expanded = list_views.expand(request, self)
            if expanded:
                from django.http import HttpResponseRedirect  # noqa: PLC0415

                return HttpResponseRedirect(expanded)
        response: HttpResponse = super().changelist_view(request, extra_context)  # type: ignore[misc]
        context = getattr(response, "context_data", None)
        if self.ui_list and isinstance(context, dict) and isinstance(context.get("cl"), UIChangeList):
            context.update(self.ui_list_context(request, context["cl"]))
            if self.ui_title:
                context["title"] = self.ui_title  # the browser tab says it too
            if request.headers.get("X-UI-Push") == "1" and is_htmx(request):
                # The Filter popover's Apply (js/components/filters.js): htmx puts the new address in the history.
                response["HX-Push-Url"] = request.get_full_path()
        return response


class UIDetailMixin:
    """A record's page on Django's change view (ui/model_admin.py; themes/dashboard/DESIGN_SYSTEM.md §8 Detail),
    for every admin (`ui_detail = False` keeps Unfold's plain form, only for a page that truly needs one).

    The page is read-only; every change starts from a button that opens a container over it (ui/containers.py: the
    drawer for the whole form, `?_edit=1`, a dialog for one fieldset, `?_fieldset=<slug>`; both Django's own change
    view: validation, save_model, history, audit; without JavaScript they are Unfold's form as a page). After a
    container saves (`HX-Trigger: ui:saved`) the page re-renders its content in place.

    The header: breadcrumbs (its list), the record's name with its status badge (the list's status column,
    `ui_status_column`, or get_ui_detail_badges), one line of key facts with copy buttons (get_ui_detail_facts:
    default the record's ID), and its actions (get_object_actions, ui/record_actions.py: up to three buttons, the
    rest in "More actions"). Then an optional strip of key facts (get_ui_key_facts), and two columns from 1200 px
    (a 12-column grid, 9 / 3, 48 px apart; never sticky):

    - main: a module per fieldset (label / value rows, read-only, a pencil that opens that fieldset's form in a
      dialog), each inline and each `ui_related` relation as a compact table (five rows, "N results", "+"; an
      ordered one: every row, to drag into another order, "Add <thing>" under it);
    - right: the rail (the newest pinned note, insights (get_ui_insights), "Details" (ID, the admin's rows,
      timestamps, related records: ui/record.py, its pencil opens the whole form in the drawer), the fieldsets
      marked `ui-aside`, and "Metadata" (a JSON field of keys and values, with its own dialog)), then "Recent
      activity" (notes, events and the creation: ui/timeline.py, with "+ Add note" when `ui_notes`) and "Events"
      (the admin's edits).

    On narrower screens one column: the rail, the main column, then the activity; on a phone too, so a record's own
    numbers (a `ui-aside` fieldset, an `aside` card from get_ui_cards) sit right under the header there, with no
    class to add. `ui_activity_aside = False` keeps the activity at the end of the main column, where it used to be;
    `ui_activity_first = True` puts it first there.

    get_object_actions(request, obj)     [ObjectAction]: the header's buttons and menu, the list row's "…"
    get_ui_details(request, obj)         [DetailRow]: rows of the rail's "Details"; a row labelled "ID" (a public
                                         ID) replaces the primary key there and in the header
    ui_details                           field names for it (instead of the method)
    get_ui_detail_facts(request, obj)    [DetailRow]: the line under the title ("Billed to <link> · €1,500.00";
                                         copy=True adds a copy button); default the ID
    get_ui_key_facts(request, obj)       [DetailRow]: a strip of 3-5 facts under the header (none by default)
    get_ui_insights(request, obj)        [DetailRow]: the rail's "Insights" ("Net spend €1,200.00")
    get_ui_detail_sections(request, obj) [DetailSection]: rail sections after "Details" ("Customer")
    ui_field_edit_url(request, obj, name) a DetailRow's `edit`: that field alone in a dialog ("Edit ✎")
    get_ui_timeline(request, obj)        [TimelineEntry]: what happened (default ui/timeline.py timeline())
    get_ui_next_step(request, obj)       NextStep: the one thing to do, on top of the main column
    ui_next_step_first                   True: the next step right under the header, across the page, before the
                                         key facts (a step to take before anything else: a review)
    get_ui_detail_title(request, obj)    the record's name (default str(obj))
    get_ui_detail_summary(request, obj)  one plain sentence under the facts
    get_ui_detail_badges(request, obj)   [(tone, text)]: the header's badges (none: the list's status column)
    get_ui_detail_status(request, obj)   HTML on the right of the header, before the actions (a record's health)
    get_ui_breadcrumbs(request, obj)     [Crumb] above the title: the record's ancestors (ui/crumbs.py: the list's
                                         section or name, back to the list with the person's filters; obj None:
                                         the add page). Its sub-pages (history, editor, wizards) add the record
    ui_parent                            a foreign key's name: the record belongs to that one ("Products › Pro plan"
                                         above a price), whose trail it takes
    get_ui_cards(request, obj)           [DetailCard]: cards of the admin's own HTML between the fieldsets'
                                         modules or in the rail
    ui_related                           reverse relations shown as tables: ("payments", ("invoices",
                                         {"columns": ("number", "total"), "title": _("Invoices")})); an entry's
                                         options: "columns", "title", "add" (False: no "+"), "order_field" (a
                                         number field of the related model: every row, in its order, dragged by a
                                         handle or moved with the arrow keys, saved in one POST; "Add <thing>"
                                         under it puts the new row last) and "remove" (True: a box per row and
                                         "Remove", which deletes those related rows, never the records they link
                                         to). ui/related_lists.py says how, and what each needs; also "rows": N
                                         (5), "more": False (no "N results" link), "open": "edit" (a row opens its
                                         edit form in the drawer; ui/record.py)
    ui_notes                             True: notes on the record ("+ Add note", the pinned note in the rail)
    ui_activity                          False: no "Recent activity" and "Events"
    ui_activity_aside                    False: "Recent activity" and "Events" at the end of the main column
                                         instead of the right column
    ui_activity_first                    True: "Recent activity" first in the main column (a payment, an invoice)
    ui_activity_title                    the activity module's title ("Recent activity"; a payment: "Timeline")
    ui_events                            False: no "Events" module; the admin's edits join the timeline
    ui_details_shown                     rows of "Details" before "Show more" (6)
    ui_eyebrow                           True: "PAYMENT" (icon + the model's name) above the title in place of a
                                         lone list crumb (off by default: the breadcrumbs say it, as Stripe's)
    ui_eyebrow_icon                      its icon (default the sidebar item's of the model's list, else "file")
    ui_edit_action                       True: "Edit <name>" is a header button (and the Details pencil); "menu":
                                         an entry of "More actions"; False: none (a record changed only by its
                                         actions and one-field dialogs)
    ui_metadata_field                    the JSON field of keys and values shown as "Metadata" with its own dialog
                                         ("metadata"; none by default): only when the page shows that field, and
                                         editable only where it isn't read-only for the person
    ui_card_templates                    {fieldset title: template}: a module's rows drawn by the admin's own
                                         template (context: module, fieldset, original)
    ui_card_after                        {fieldset title: template}: more under a module's rows
    A fieldset with `"classes": ("ui-aside",)` is a module in the rail; with "ui-form-only" it is in the edit form
    only (the page shows those values its own way: a breakdown, the rail).
    """

    ui_detail: ClassVar[bool | None] = None  # None: the theme's record page unless the admin needs Unfold's
    ui_details: ClassVar[Sequence[str]] = ()
    # A fieldset drawn by the admin's own template instead of label / value rows (by its title).
    ui_card_templates: ClassVar[dict[Any, str]] = {}
    # More under a fieldset module's rows (by its title).
    ui_card_after: ClassVar[dict[Any, str]] = {}
    ui_related: ClassVar[Sequence[Any]] = ()
    ui_notes: ClassVar[bool] = False
    ui_activity: ClassVar[bool] = True
    ui_activity_aside: ClassVar[bool] = True
    ui_activity_first: ClassVar[bool] = False
    ui_next_step_first: ClassVar[bool] = False
    ui_metadata_field: ClassVar[str | None] = None
    ui_activity_title: ClassVar[Any] = None
    ui_events: ClassVar[bool] = True
    ui_details_shown: ClassVar[int] = 6
    ui_eyebrow: ClassVar[bool] = False
    ui_parent: ClassVar[str | None] = None
    ui_eyebrow_icon: ClassVar[str | None] = None
    ui_edit_action: ClassVar[bool | str] = True

    model: type[Model]
    opts: Any

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.ui_detail is None:
            self.ui_detail = policy.wants_detail(self)
        if self.ui_detail:
            self.change_form_template = "ui/admin/detail_form.html"
        # Deleting asks in a red dialog over the record (a page when opened
        # directly); the history is the theme's list of what happened.
        if not policy.own(self, "delete_confirmation_template"):
            self.delete_confirmation_template = "ui/admin/delete.html"
        if not policy.own(self, "object_history_template"):
            self.object_history_template = "ui/admin/history.html"

    def get_urls(self) -> list[Any]:
        """The record page's own views (ui/record_views.py): notes and the metadata dialog. Before the admin's
        own URLs: its catch-all <path:object_id>/ redirect would swallow them otherwise."""
        from django.urls import path  # noqa: PLC0415

        from . import record_views  # noqa: PLC0415

        def view(function: Any) -> Any:
            def wrapped(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
                return function(self, request, *args, **kwargs)  # type: ignore[no-any-return]

            return self.admin_site.admin_view(wrapped)  # type: ignore[attr-defined]

        name = f"{self.opts.app_label}_{self.opts.model_name}"
        own = [
            path("<path:object_id>/metadata/", view(record_views.metadata), name=f"{name}_metadata"),
            path("<path:object_id>/row-menu/", view(record_views.row_menu), name=f"{name}_row_menu"),
            path("<path:object_id>/field/<str:field_name>/", view(record_views.field_edit), name=f"{name}_field"),
            path("<path:object_id>/notes/", view(record_views.note_add), name=f"{name}_note_add"),
            path("<path:object_id>/notes/<int:note_id>/pin/", view(record_views.note_pin), name=f"{name}_note_pin"),
            path("<path:object_id>/notes/<int:note_id>/delete/", view(record_views.note_delete),
                 name=f"{name}_note_delete"),
            path("<path:object_id>/related/<str:accessor>/order/", view(record_views.related_order),
                 name=f"{name}_related_order"),
            path("<path:object_id>/related/<str:accessor>/remove/", view(record_views.related_remove),
                 name=f"{name}_related_remove"),
        ]  # fmt: skip
        return own + super().get_urls()  # type: ignore[misc]

    def check(self, **kwargs: Any) -> list[Any]:
        """Django's checks of the admin, and its `ui_related` entries' (ui/related_lists.py: E301, E302)."""
        from . import related_lists  # noqa: PLC0415

        return [*super().check(**kwargs), *related_lists.check(self)]  # type: ignore[misc]

    def get_ui_detail_title(self, request: HttpRequest, obj: Any) -> str:
        """The record's name in the header (default: str(obj))."""
        return str(obj)

    def get_ui_detail_summary(self, request: HttpRequest, obj: Any) -> str | Promise | None:
        return None

    def get_ui_next_step(self, request: HttpRequest, obj: Any) -> Any:
        return None

    def get_ui_detail_facts(self, request: HttpRequest, obj: Any) -> list[Any]:
        """The line of key facts under the title ([DetailRow]); default: the record's ID with a copy button."""
        from . import record  # noqa: PLC0415
        from .pages import DetailRow  # noqa: PLC0415

        return [DetailRow(_("ID"), record.record_id(self, request, obj), mono=True, copy=True)]

    def get_ui_key_facts(self, request: HttpRequest, obj: Any) -> list[Any]:
        """A strip of 3-5 key facts under the header ([DetailRow]: "Last update", "Customer", "Payment method")."""
        return []

    def get_ui_insights(self, request: HttpRequest, obj: Any) -> list[Any]:
        """The rail's "Insights" ([DetailRow]: "Net spend €1,200.00"); none: no module."""
        return []

    def get_ui_timeline(self, request: HttpRequest, obj: Any) -> list[Any]:
        """What happened to the record, newest first (ui/timeline.py TimelineEntry): notes, audit events, edits.
        Add entries derived from the record ("Payment started") and keep the order."""
        from .timeline import timeline  # noqa: PLC0415

        return timeline(request, obj)

    def get_ui_detail_badges(self, request: HttpRequest, obj: Any) -> list[tuple[str, Any]]:
        """Pills after the record's name: [(tone, text)], e.g. ("bad", "Offline")."""
        return []

    def get_ui_detail_status(self, request: HttpRequest, obj: Any) -> str:
        """HTML on the right of the header, before the actions ("" = none)."""
        return ""

    def get_ui_breadcrumbs(self, request: HttpRequest, obj: Any = None) -> list[Any]:
        """The ancestors of the record's page (`obj` None: the add page): ui/crumbs.py default_trail."""
        from . import crumbs  # noqa: PLC0415

        return crumbs.default_trail(self, request, obj)

    def get_ui_detail_sections(self, request: HttpRequest, obj: Any) -> list[Any]:
        """More sections of the rail after "Details" (ui.record.DetailSection: a title and DetailRows), e.g. a
        payment's "Customer" (ID, name, email)."""
        return []

    def ui_field_edit_url(self, request: HttpRequest, obj: Any, name: str) -> str:
        """A DetailRow's `edit`: that field in its own dialog, for whoever may change it there ("" otherwise)."""
        from . import record  # noqa: PLC0415

        return record.field_edit_url(self, request, obj, name)

    def get_ui_cards(self, request: HttpRequest, obj: Any) -> list[Any]:
        """Cards of the admin's own HTML (ui.pages.DetailCard): read-only
        views like a record's hardware. `before` names the fieldset a card
        goes before ("" = after the last one); `aside` puts it on the right."""
        return []

    def get_object_actions(self, request: HttpRequest, obj: Any) -> list[Any]:
        """The record's actions (ui/record_actions.py ObjectAction): its header buttons, "More actions" and its list
        row's "…" menu. Default: the Unfold detail actions, Edit, Duplicate, Archive, View history, Delete."""
        from .record_actions import default_object_actions  # noqa: PLC0415

        return default_object_actions(self, request, obj)

    def get_ui_details(self, request: HttpRequest, obj: Any) -> list[Any]:
        from django.contrib.admin.utils import display_for_field, label_for_field, lookup_field  # noqa: PLC0415

        from ..widgets.rich_text import rich_text_html, shows_rich_text  # noqa: PLC0415
        from .pages import DetailRow  # noqa: PLC0415

        rows = []
        for name in self.ui_details:
            admin: Any = self
            field, _attr, value = lookup_field(name, obj, admin)
            label = label_for_field(name, self.model, admin)
            if isinstance(value, bool):
                shown: Any = _("Yes") if value else _("No")
            elif value and shows_rich_text(self, field):
                shown = rich_text_html(str(value))
            else:
                shown = display_for_field(value, field, "") if field is not None else value
            rows.append(DetailRow(capfirst(str(label)), shown if shown not in ("", None) else None))
        return rows

    def render_change_form(
        self, request: HttpRequest, context: dict[str, Any], *args: Any, **kwargs: Any
    ) -> HttpResponse:
        from . import record  # noqa: PLC0415

        obj = context.get("original")
        # The form in a drawer or a dialog (ui/containers.py) needs none of the record page's context.
        container_form = getattr(request, "_ui_container_form", False)
        if self.ui_detail and obj is not None and not container_form and record.wants_record_page(request):
            context.update(self.ui_record_context(request, obj, context))
        return super().render_change_form(request, context, *args, **kwargs)  # type: ignore[misc, no-any-return]

    def ui_record_context(self, request: HttpRequest, obj: Any, context: dict[str, Any]) -> dict[str, Any]:
        """What the read-only record page draws (detail_form.html)."""
        from . import crumbs, record, record_actions, record_views  # noqa: PLC0415

        adminform = context["adminform"]
        badges = list(self.get_ui_detail_badges(request, obj))
        metadata = record.metadata_field(self, request, obj)
        # The list's status column, unless the admin names its own badges (the same status, often); the status it
        # says isn't a module row again ("Status  Paid").
        status_badge = "" if badges else record.status_badge(self, request, obj)
        shown_as_badge = {record.status_field(self, request)} - {""} if status_badge else set()
        modules = record.fieldset_modules(self, request, obj, adminform, skip={metadata}, elsewhere=shown_as_badge)
        can_change = self.has_change_permission(request, obj)  # type: ignore[attr-defined]
        # An aside fieldset called "Details" joins the rail's "Details" (one, never two).
        merged = [module for module in modules if module.aside and record.is_details(module)]
        modules = [module for module in modules if module not in merged]
        main = [module for module in modules if not module.aside]
        key_facts = list(self.get_ui_key_facts(request, obj))
        merged_rows = [row for module in merged for row in module.rows]
        details = record.rail_rows(
            self, request, obj, skip=record.module_fields(main), merged=merged_rows, taken=key_facts
        )
        table_modules = [
            *record.inline_modules(self, request, obj, context.get("inline_admin_formsets")),
            *record.related_modules(self, request, obj),
        ]
        details_edit = (
            record_actions.edit_url(self, obj)
            if can_change and self.ui_edit_action is True and any(m.edit for m in modules)
            else ""
        )
        found = {
            "ui_record": obj,
            "ui_page": PageHeader(
                title=self.get_ui_detail_title(request, obj),
                summary=self.get_ui_detail_summary(request, obj),
                badges=badges,  # type: ignore[arg-type]
                crumbs=crumbs.trail(self, request, obj),
            ),
            "ui_facts": list(self.get_ui_detail_facts(request, obj)),
            "ui_key_facts": key_facts,
            "ui_insights": list(self.get_ui_insights(request, obj)),
            "ui_detail_sections": list(self.get_ui_detail_sections(request, obj)),
            "ui_cards": self._ui_cards_by_place(request, obj, adminform),
            "ui_main_modules": main,
            "ui_rail_modules": [module for module in modules if module.aside],
            "ui_details_rows": details,
            "ui_details_shown": self.ui_details_shown,
            "ui_details_edit": details_edit,
            "ui_details_edit_rows": containers.adminform_rows(adminform) if details_edit else "",
            "ui_eyebrow": record.eyebrow(self, context) if self.ui_eyebrow else None,
            "ui_detail_badge": status_badge,
            "ui_table_modules": table_modules,
            # Ordered lists' rows fill their "…" when it opens: the page's one menu for them.
            "ui_row_menu_host": any(row.menu_url for module in table_modules for row in module.rows),
            "ui_order_guard": any(module.reorder for module in table_modules),  # leaving an unsaved order asks
            "ui_metadata": metadata,
            "ui_metadata_rows": record.metadata_rows(obj, metadata) if metadata else [],
            "ui_metadata_edit": (
                record_actions.admin_url(self, "metadata", obj.pk)
                if record.metadata_editable(self, request, obj, metadata)
                else ""
            ),
            "ui_next_step": self.get_ui_next_step(request, obj),
            "ui_next_step_first": self.ui_next_step_first,
            "ui_header_actions": record_actions.header_actions(record_actions.object_actions(self, request, obj)),
            "ui_detail_status": self.get_ui_detail_status(request, obj),
            "ui_activity_on": self.ui_activity,
            "ui_activity_first": self.ui_activity_first,
        }
        if self.ui_activity or self.ui_notes:
            found.update(record_views.activity_context(self, request, obj))
        return found

    def render_delete_form(self, request: HttpRequest, context: dict[str, Any]) -> HttpResponse:
        """What goes with the record, in words ("3 orders", "1 site"),
        leaving out the record itself."""
        from django.apps import apps  # noqa: PLC0415
        from django.utils.translation import ngettext  # noqa: PLC0415

        names = {str(m._meta.verbose_name_plural): m._meta for m in apps.get_models()}
        own = str(self.opts.verbose_name_plural)
        goes = []
        for plural, count in dict(context.get("model_count") or {}).items():
            left = count - 1 if str(plural) == own else count
            meta = names.get(str(plural))
            if left <= 0:
                continue
            singular = str(meta.verbose_name) if meta is not None else str(plural)
            name = singular if left == 1 else str(plural)
            goes.append(ngettext("%(n)d %(name)s", "%(n)d %(name)s", left) % {"n": left, "name": name})
        context["ui_goes"] = goes
        obj = context.get("object")
        if obj is not None:  # opened as a page: "Customers › Maple Mobility" above "Delete customer"
            from . import crumbs  # noqa: PLC0415

            context["ui_delete_page"] = {
                "title": capfirst(_("Delete %(name)s") % {"name": self.opts.verbose_name}),
                "crumbs": crumbs.within(self, request, obj),
            }
        response: HttpResponse = super().render_delete_form(request, context)  # type: ignore[misc]
        return response

    def history_view(
        self, request: HttpRequest, object_id: str, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        """What happened to the record, newest first (ui/admin/history.html):
        its audit events, and the admin's own log of edits. Permission first (of no record: may they view any?),
        before the events are read: Django's own history view says "doesn't exist" before it asks, so a record the
        person may not see would answer otherwise than a missing one."""
        from . import crumbs  # noqa: PLC0415

        obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]
        if not self.has_view_or_change_permission(request, obj):  # type: ignore[attr-defined]
            raise PermissionDenied
        events = history_events(self.get_ui_timeline(request, obj)) if obj is not None else []
        page = None
        if obj is not None:
            page = PageHeader(
                title=_("History"),
                summary=_("Everything that happened to %(name)s, newest first.")
                % {"name": obj},
                crumbs=crumbs.within(self, request, obj),
            )  # fmt: skip
        context = {**(extra_context or {}), "ui_page": page, "ui_events": events}
        response: HttpResponse = super().history_view(request, object_id, context)  # type: ignore[misc]
        return response

    def _ui_cards_by_place(self, request: HttpRequest, obj: Any, adminform: Any) -> dict[str, Any]:
        """{"before": {"fieldset-<n>": [html]}, "end": [html], "aside": [html]}."""
        numbers = {str(fieldset.name or ""): f"fieldset-{index}" for index, fieldset in enumerate(adminform, 1)}
        placed: dict[str, Any] = {"before": {}, "end": [], "aside": []}
        for card in self.get_ui_cards(request, obj):
            if card.aside:
                placed["aside"].append(card.html)
            elif str(card.before) in numbers and card.before:
                placed["before"].setdefault(numbers[str(card.before)], []).append(card.html)
            else:
                placed["end"].append(card.html)
        return placed

    def _ui_detail_url(self, name: str, *args: Any) -> str:
        try:
            return reverse(f"admin:{self.opts.app_label}_{self.opts.model_name}_{name}", args=args)
        except NoReverseMatch:
            return ""


ADD_PREVIEW_VAR = "ui_preview"


class UIAddDialogMixin:
    """The theme's add form ("Add order"), on for every admin. The add button opens it in the container the
    admin's `ui_add_container` names (ui/containers.py: the drawer by default, a dialog, or a page).

    ui_add_dialog       False: the add button opens Unfold's add page
    ui_add_fields       ask only these fields (the rest: the model's defaults)
    ui_add_summary      one sentence under the dialog's title
    ui_add_form         a form of its own instead of the ModelForm: a plain
                        Form taking `request=`, whose save() returns the new
                        record (and does the work: services, audit)
    ui_add_preview      with ui_add_form: a template drawn under the fields
                        and drawn again as they change (context: form), e.g.
                        the name a new order gets
    get_ui_add_next     where a new record takes you (its page)
    get_ui_add_message  the toast once it is added ("Lab added.")
    ui_add_done         with ui_add_form: a template the dialog shows once the
                        record is added, instead of going to its page (context:
                        obj, next, add_url): what happened, what comes next and
                        a button to its page. Opened as a page: its page.

    An admin with an add_view of its own (a change request form, ...) keeps
    it unless it sets ui_add_dialog = True or ui_add_form (ui/policy.py).

    The form posts to the add page itself: with the ModelForm it is
    Django's add_view (validation, save_model, history, audit, permissions);
    errors come back in the container. Opened directly (a new tab, no
    JavaScript) the add page shows the same form as a page.
    """

    ui_add_dialog: bool | None = None  # None: a dialog unless the admin needs its own add page (ui/policy.py)
    ui_add_fields: ClassVar[Sequence[str]] = ()
    ui_add_summary: ClassVar[str | Promise | None] = None
    ui_add_form: ClassVar[type[forms.BaseForm] | None] = None
    ui_add_preview: ClassVar[str | None] = None
    ui_add_done: ClassVar[str | None] = None

    model: type[Model]
    opts: Any

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.ui_add_dialog is None:
            self.ui_add_dialog = policy.wants_add_dialog(self) and not _own_add_view(type(self))
        if self.ui_add_dialog:
            self.add_form_template = "ui/admin/add_form.html"

    def get_form(self, request: HttpRequest, obj: Any = None, change: bool = False, **kwargs: Any) -> Any:
        """A required field left empty says which one ("Name is required."), not Django's "This field is required."."""
        form = super().get_form(request, obj, change=change, **kwargs)  # type: ignore[misc]
        if self.ui_add_dialog or obj is not None:
            name_required_fields(form.base_fields)
        return form

    def get_fieldsets(self, request: HttpRequest, obj: Any = None) -> Any:
        if obj is None and self.ui_add_dialog and self.ui_add_fields:
            return [(None, {"fields": list(self.ui_add_fields)})]
        return super().get_fieldsets(request, obj)  # type: ignore[misc]

    def get_ui_add_next(self, request: HttpRequest, obj: Any) -> str:
        """The new record's page (or the list, for whom may not open it)."""
        may_open = self.has_view_or_change_permission(request, obj)  # type: ignore[attr-defined]
        return _admin_url(self.opts, "change", obj.pk) if may_open else _admin_url(self.opts, "changelist")

    def get_ui_add_message(self, request: HttpRequest, obj: Any) -> str:
        return _("%(name)s added.") % {"name": obj}

    def ui_add_attrs(self) -> dict[str, str]:
        """A link to the add page that opens the dialog instead."""
        return dialog_attrs(_admin_url(self.opts, "add")) if self.ui_add_dialog else {}

    def _ui_add_context(
        self, request: HttpRequest, rows: list[dict[str, Any]], form: Any, extra_rows: int = 0
    ) -> dict[str, Any]:
        from . import crumbs  # noqa: PLC0415

        name = self.opts.verbose_name
        label = getattr(self, "ui_add_label", None) or _("Add %(name)s") % {"name": name}
        shown = [row for row in rows if not (row.get("bound") is not None and row["bound"].is_hidden)]
        return {
            "ui_add": {
                "title": label,
                "summary": self.ui_add_summary,
                "label": label,
                "rows": rows,
                "wide": len(shown) + extra_rows > 4,
                "errors": form.non_field_errors() if form is not None else [],
                "url": _admin_url(self.opts, "add") + _back_query(request),
                "cancel": _admin_url(self.opts, "changelist"),
                "preview": self.ui_add_preview,
                "multipart": bool(form is not None and form.is_multipart()),
                "dialog": getattr(request, "htmx", None) is not None and request.htmx.target == "modal-content",  # type: ignore[attr-defined]
            },
            "ui_page": PageHeader(title=label, summary=self.ui_add_summary, crumbs=crumbs.trail(self, request)),
            "form": form,
        }

    def render_change_form(
        self, request: HttpRequest, context: dict[str, Any], *args: Any, **kwargs: Any
    ) -> HttpResponse:
        add = kwargs.get("add", args[0] if args else False)  # Django: (request, context, add, ...)
        if self.ui_add_dialog and add and not getattr(request, "_ui_container_form", False):
            rows: list[dict[str, Any]] = []
            for fieldset in context["adminform"]:
                for line in fieldset:
                    for field in line:
                        if field.is_readonly:
                            rows.append({"label": field.field["label"], "value": field.contents()})
                        else:
                            rows.append({"bound": field.field})
            context.update(self._ui_add_context(request, rows, context["adminform"].form))
        return super().render_change_form(request, context, *args, **kwargs)  # type: ignore[misc, no-any-return]

    def response_add(self, request: HttpRequest, obj: Any, post_url_continue: Any = None) -> HttpResponse:
        response: HttpResponse = super().response_add(request, obj, post_url_continue)  # type: ignore[misc]
        popup = "_popup" in request.POST or "_continue" in request.POST or "_addanother" in request.POST
        if self.ui_add_dialog and response.status_code in {301, 302} and not popup:
            back = _back(request)
            if back and is_htmx(request):
                return _reload(back)  # the page behind the dialog, loaded again with its toast
            response["Location"] = back or self.get_ui_add_next(request, obj)
        return response

    def add_view(self, request: HttpRequest, form_url: str = "", extra_context: Any = None) -> HttpResponse:
        if (
            self.ui_add_dialog
            and self.ui_add_form is None
            and is_htmx(request)
            and request.htmx.target == "modal-content"  # type: ignore[attr-defined]
            # Permission first: no form built (to choose the dialog) for whoever may not add.
            and self.has_add_permission(request)  # type: ignore[attr-defined]
            and self._ui_add_scripts(request)
        ):
            # Widgets with scripts of their own don't work in a swapped dialog: the add page opens as a page.
            from django.http import HttpResponse as Response  # noqa: PLC0415

            return Response(status=204, headers={"HX-Redirect": request.get_full_path()})
        if not (self.ui_add_dialog and self.ui_add_form is not None):
            return super().add_view(request, form_url, extra_context)  # type: ignore[misc, no-any-return]
        return self._ui_add_own_form(request)

    def _ui_add_scripts(self, request: HttpRequest) -> bool:
        form = self.get_form(request)  # type: ignore[attr-defined]
        if any(getattr(field.widget.media, "_js", None) for field in form.base_fields.values()):
            return True
        return any(
            getattr(inline, "ordering_field", None)
            for inline in self.get_inline_instances(request)  # type: ignore[attr-defined]
        )

    def _ui_add_own_form(self, request: HttpRequest) -> HttpResponse:
        from django.contrib import messages  # noqa: PLC0415
        from django.core.exceptions import PermissionDenied, ValidationError  # noqa: PLC0415
        from django.http import HttpResponse as Response  # noqa: PLC0415
        from django.http import HttpResponseRedirect  # noqa: PLC0415
        from django.template.loader import render_to_string  # noqa: PLC0415
        from django.template.response import TemplateResponse  # noqa: PLC0415

        if not self.has_add_permission(request):  # type: ignore[attr-defined]
            raise PermissionDenied
        form_class: Any = self.ui_add_form
        posted = request.method == "POST"
        form = form_class(request.POST if posted else None, request.FILES if posted else None, request=request)
        if posted and request.GET.get(ADD_PREVIEW_VAR) and self.ui_add_preview:
            return Response(render_to_string(self.ui_add_preview, {"form": form}, request=request))
        if posted and form.is_valid():
            try:
                obj = form.save()
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                in_dialog = getattr(request, "htmx", None) is not None and (
                    request.htmx.target == "modal-content"  # type: ignore[attr-defined]
                )
                if self.ui_add_done and in_dialog:
                    done = {
                        "obj": obj,
                        "next": _back(request) or self.get_ui_add_next(request, obj),
                        "add_url": request.get_full_path(),
                    }
                    added = TemplateResponse(request, self.ui_add_done, done)
                    added["HX-Trigger"] = "ui-added"  # the list behind the dialog redraws
                    return added
                said = self.get_ui_add_message(request, obj)
                if said:  # "": the admin said it itself (e.g. with an action)
                    messages.success(request, said)
                back = _back(request)
                if back and is_htmx(request):
                    return _reload(back)
                return HttpResponseRedirect(back or self.get_ui_add_next(request, obj))
        from ..sites import superapp_admin_site  # noqa: PLC0415

        context = {
            **superapp_admin_site.each_context(request),
            "opts": self.opts,
            "title": getattr(self, "ui_add_label", None) or _("Add %(name)s") % {"name": self.opts.verbose_name},
            "media": form.media,
            **self._ui_add_context(
                request,
                [{"bound": bound} for bound in form],
                form,
                extra_rows=1 if self.ui_add_preview else 0,
            ),
        }
        return TemplateResponse(request, "ui/admin/add_form.html", context)


def action_nav(
    model_admin: Any, request: HttpRequest, provided: Any, object_id: Any, *, row: bool = False
) -> tuple[list[Action], list[MenuItem]]:
    """A record's Unfold actions (`actions_detail` / `actions_row`) as the
    theme shows them: plain actions as buttons, grouped ones ({"title",
    "items"}) in one "…" menu after a separator per group. An action is red
    when its variant or its group's is DANGER or its name is in the admin's
    `ui_danger_actions`; one with a dialog opens in the dialog; one that
    changes something is a button that POSTs (utils/post_actions.py). A
    PRIMARY action is the accent button, first; destructive buttons come last."""
    from django.middleware.csrf import get_token  # noqa: PLC0415
    from django.urls import reverse  # noqa: PLC0415
    from unfold.enums import ActionVariant  # noqa: PLC0415

    from ..utils.post_actions import runs_on_post  # noqa: PLC0415

    object_id = str(object_id)  # as text, as on the record page: Unfold skips a falsy id, and a pk may be 0
    allowed = model_admin.get_actions_row(request) if row else model_admin.get_actions_detail(request, object_id)
    navigation = model_admin._get_actions_navigation(provided, allowed, object_id)
    site = model_admin.admin_site.name
    posted = {reverse(f"{site}:{a.action_name}", args=(object_id,)) for a in allowed if runs_on_post(a.method)}
    token = get_token(request) if posted else ""
    danger_names = set(getattr(model_admin, "ui_danger_actions", ()))

    def is_danger(item: dict[str, Any], group: dict[str, Any] | None) -> bool:
        path = str(item["path"]).rstrip("/")
        return (
            item.get("variant") == ActionVariant.DANGER
            or (group is not None and group.get("variant") == ActionVariant.DANGER)
            or any(path.endswith("/" + name) for name in danger_names)
        )

    def attrs(item: dict[str, Any]) -> dict[str, str]:
        extra = {str(k): str(v) for k, v in (item.get("attrs") or {}).items()}
        if item.get("dialog"):
            extra.update(dialog_attrs(item["path"]))
        # Its GET shows a page at most; still never prerendered on hover.
        extra["data-no-prefetch"] = ""
        return extra

    buttons: list[Action] = []
    menu: list[MenuItem] = []
    for entry in navigation:
        if "items" not in entry:
            buttons.append(
                Action(
                    entry["title"],
                    href=entry["path"],
                    icon=entry.get("icon") or "",
                    variant="primary" if entry.get("variant") == ActionVariant.PRIMARY else "default",
                    attrs=attrs(entry),
                    css="el-btn-dangerous" if is_danger(entry, None) else "",
                    post=entry["path"] in posted,
                    token=token if entry["path"] in posted else "",
                )
            )
            continue
        if menu:
            menu.append(MenuItem(separator=True))
        menu.extend(
            MenuItem(
                item["title"],
                href=item["path"],
                icon=item.get("icon") or "",
                danger=is_danger(item, entry),
                attrs=attrs(item),
                post=item["path"] in posted,
                token=token if item["path"] in posted else "",
            )
            for item in entry["items"]
        )
    # A primary action first, destructive ones last (DESIGN_SYSTEM.md §8 Detail).
    buttons.sort(key=lambda button: (button.variant != "primary", "dangerous" in button.css))
    return buttons, menu


HISTORY_ICONS = {"note": "message", "event": "history", "created": "plus", "change": "edit"}


def history_events(entries: list[Any]) -> list[dict[str, Any]]:
    """A record's timeline (ui/timeline.py) as the history page's rows: what (an edit's own words, a note's text),
    by whom, when, the audit entry's page for whoever may read the audit trail."""
    from django.utils.html import format_html  # noqa: PLC0415

    rows = []
    for entry in entries:
        if entry.kind == "note":
            what: Any = format_html("{}: {}", entry.title, entry.body)
        else:
            what = entry.body if entry.kind == "change" and entry.body else entry.title
        rows.append({"what": what, "by": entry.by, "at": entry.at, "href": entry.href,
                     "icon": HISTORY_ICONS.get(entry.kind, "history")})  # fmt: skip
    return rows


def name_required_fields(fields: Any) -> None:
    """Each required field's "required" message names it ("Name is required."),
    unless the form says something of its own already."""
    from django import forms  # noqa: PLC0415

    generic = forms.Field.default_error_messages["required"]
    for field in fields.values():
        if field.required and str(field.error_messages.get("required")) == str(generic):
            field.error_messages = {
                **field.error_messages,
                "required": _("%(label)s is required.") % {"label": capfirst(str(field.label))},
            }


def dialog_attrs(url: str) -> dict[str, str]:
    """A link's attributes that load `url` into the dialog (#modal-content)
    and open it; the href stays for a new tab and for no JavaScript. Inside
    a form or card with its own hx-select the link selects nothing (htmx
    inherits hx-select: the dialog would stay empty)."""
    return {
        "hx-get": url,
        "hx-target": "#modal-content",
        "hx-select": "unset",
        "hx-swap": "innerHTML",
        "hx-push-url": "false",
        "x-on:htmx:after-on-load": "openModal = true",
        "data-no-prefetch": "",
    }


def _own_add_view(cls: type) -> bool:
    """The admin answers its add page itself (e.g. a change request form)
    and doesn't say `ui_add_dialog = True` next to it: no dialog."""
    for klass in cls.__mro__:
        if klass is UIAddDialogMixin:
            return False
        if klass.__module__ == containers.__name__:
            continue  # the theme's own add view (a container), not the project's
        if "ui_add_dialog" in vars(klass) or "ui_add_form" in vars(klass):
            return False
        if "add_view" in vars(klass):
            return True
    return False


def look_attrs(obj: Any) -> dict[str, str]:
    """A record named on another page opens its quick look over that page
    (themes/dashboard/DESIGN_SYSTEM.md): the attributes for its link, whose href
    stays the record's page (Ctrl/⌘, Shift, Alt or the middle button open
    it as a page). {} when its admin has no quick look. The look is its
    list's (?look=<pk>, HX-Target modal-content); it keeps ?look in the
    address only on that list."""
    from ..sites import superapp_admin_site  # noqa: PLC0415

    model = type(obj)
    found = superapp_admin_site._registry.get(model)
    if found is None or not getattr(found, "ui_quick_look", None):
        return {}
    url = _admin_url(model._meta, "changelist")
    if not url:
        return {}
    return {
        "hx-get": f"{url}?{LOOK_VAR}={obj.pk}",
        # A plain click only (list.js turns it into "ui-look"; no eval).
        "hx-trigger": "ui-look",
        "data-look-link": "",
        "hx-target": "#modal-content",
        "hx-swap": "innerHTML",
        "hx-push-url": "false",
        "x-on:htmx:after-on-load": "openModal = true",
        "data-no-prefetch": "",
    }


def look_link(obj: Any, text: Any = None, css: str = "el-mono text-primary-text") -> SafeString:
    """A link to the record's page that opens its quick look (look_attrs)."""
    from django.utils.html import format_html, format_html_join  # noqa: PLC0415

    page = _admin_url(type(obj)._meta, "change", obj.pk)
    extra = format_html_join("", ' {}="{}"', look_attrs(obj).items())
    return format_html('<a class="{}" href="{}"{}>{}</a>', css, page, extra,
                       obj if text is None else text)  # fmt: skip


BACK_VAR = "back"


def _back(request: HttpRequest) -> str:
    """Where an add dialog opened over another page goes back to after the
    save (`?back=/portal/…`): a
    path of this site only, else ""."""
    from django.utils.http import url_has_allowed_host_and_scheme  # noqa: PLC0415

    back = str(request.GET.get(BACK_VAR) or "")
    if back.startswith(admin_prefix()) and url_has_allowed_host_and_scheme(
        back, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return back
    return ""


def admin_prefix() -> str:
    """The admin's path prefix ("/portal/")."""
    return reverse("admin:index")


def _reload(path: str) -> HttpResponse:
    """The page behind a dialog, loaded again in full (its own step, its
    new rows, the toast): not into the dialog."""
    from django.http import HttpResponse as Response  # noqa: PLC0415

    return Response(status=200, headers={"HX-Redirect": path})


def _back_query(request: HttpRequest) -> str:
    """The add form posts to itself with its ?back= kept."""
    from urllib.parse import urlencode  # noqa: PLC0415

    back = _back(request)
    return f"?{urlencode({BACK_VAR: back})}" if back else ""


def _admin_url(opts: Any, name: str, *args: Any) -> str:
    try:
        return reverse(f"admin:{opts.app_label}_{opts.model_name}_{name}", args=args)
    except NoReverseMatch:
        return ""


class UIMessagesMixin:
    """Our short words after Django's admin saves, not
    Django's ("The group “x” was added successfully.", "You may edit it
    again below."): "x added." (get_ui_add_message), "Saved.", "Customer deleted"."""

    opts: Any

    def message_user(self, request: HttpRequest, message: Any, level: int = 20,
                     *args: Any, **kwargs: Any) -> None:  # fmt: skip
        from django.contrib import messages  # noqa: PLC0415

        ours = getattr(request, "_ui_say", None)
        if ours is not None and level == messages.SUCCESS:
            request._ui_say = None  # type: ignore[attr-defined]
            message = ours
        super().message_user(request, message, level, *args, **kwargs)  # type: ignore[misc]

    def response_add(self, request: HttpRequest, obj: Any, post_url_continue: Any = None) -> Any:
        say = getattr(self, "get_ui_add_message", None)
        request._ui_say = say(request, obj) if say else _("%(name)s added.") % {"name": obj}  # type: ignore[attr-defined]
        return super().response_add(request, obj, post_url_continue)  # type: ignore[misc]

    def response_change(self, request: HttpRequest, obj: Any) -> Any:
        request._ui_say = _("Saved.")  # type: ignore[attr-defined]
        response = super().response_change(request, obj)  # type: ignore[misc]
        location = response.get("Location") if response.status_code in {301, 302} else None
        if location:  # saved: the card closes (?edit=<n> opened it, 131)
            response["Location"] = _without_param(location, "edit")
        return response

    def response_delete(self, request: HttpRequest, obj_display: Any, obj_id: Any) -> Any:
        # Short (a toast: under 30 characters), and the record's kind, not its name.
        request._ui_say = _("%(kind)s deleted") % {"kind": capfirst(self.opts.verbose_name)}  # type: ignore[attr-defined]
        return super().response_delete(request, obj_display, obj_id)  # type: ignore[misc]


class UIComboMixin:
    """The searchable selector (ui.widgets.Combo) for every choice,
    foreign-key, many-to-many and yes/no/unknown field of the admin's forms,
    instead of Unfold's plain select. Fields the admin lists in
    `radio_fields`, `raw_id_fields`, `autocomplete_fields`,
    `filter_horizontal` / `filter_vertical`, or gives a widget of its own,
    keep theirs."""

    radio_fields: Any
    raw_id_fields: Sequence[str]
    filter_horizontal: Sequence[str]
    filter_vertical: Sequence[str]

    def _ui_combo_ok(self, db_field: Any, request: HttpRequest, kwargs: dict[str, Any]) -> bool:
        autocomplete = self.get_autocomplete_fields(request)  # type: ignore[attr-defined]
        return "widget" not in kwargs and db_field.name not in {
            *self.radio_fields, *self.raw_id_fields, *autocomplete,
            *self.filter_horizontal, *self.filter_vertical,
        }  # fmt: skip

    def formfield_for_choice_field(self, db_field: Any, request: HttpRequest, **kwargs: Any) -> Any:
        from .widgets import Combo  # noqa: PLC0415

        if self._ui_combo_ok(db_field, request, kwargs):
            kwargs["widget"] = Combo()
        return super().formfield_for_choice_field(db_field, request, **kwargs)  # type: ignore[misc]

    def formfield_for_foreignkey(self, db_field: Any, request: HttpRequest, **kwargs: Any) -> Any:
        from .widgets import Combo  # noqa: PLC0415

        if self._ui_combo_ok(db_field, request, kwargs):
            kwargs["widget"] = Combo(attrs=self._ui_quick_add(db_field, request))
            kwargs.setdefault("empty_label", "")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)  # type: ignore[misc]

    def _ui_quick_add(self, db_field: Any, request: HttpRequest) -> dict[str, str]:
        """The selector's "+ Add “<typed>”" (combo.js, ui/containers.py): the related admin's add form in a dialog,
        for whoever may add one there (its theme's add form, on this admin's site)."""
        from urllib.parse import urlencode  # noqa: PLC0415

        site = getattr(self, "admin_site", None)
        related = getattr(site, "_registry", {}).get(db_field.related_model)
        if related is None or not getattr(related, "ui_add_dialog", False) or not related.has_add_permission(request):
            return {}
        opts = db_field.related_model._meta
        try:
            url = reverse(f"{site.name}:{opts.app_label}_{opts.model_name}_add")  # type: ignore[union-attr]
        except NoReverseMatch:
            return {}
        target = db_field.remote_field.field_name
        if target and target != opts.pk.name:
            url += "?" + urlencode({"_to_field": target})
        return {
            "data-quick-add": url,
            "data-quick-add-words": _("Add “{typed}”"),
            "data-quick-add-title": capfirst(_("Add %(name)s") % {"name": opts.verbose_name}),
        }

    def formfield_for_manytomany(self, db_field: Any, request: HttpRequest, **kwargs: Any) -> Any:
        from .widgets import ComboMultiple  # noqa: PLC0415

        combo = self._ui_combo_ok(db_field, request, kwargs)
        if combo:
            kwargs["widget"] = ComboMultiple()
        formfield = super().formfield_for_manytomany(db_field, request, **kwargs)  # type: ignore[misc]
        if combo and formfield is not None:
            formfield.widget.attrs["class"] = "el-select"  # Unfold puts its select classes back
        return formfield

    def formfield_for_nullboolean_field(self, db_field: Any, request: HttpRequest, **kwargs: Any) -> Any:
        from .widgets import Combo, ComboNullBoolean  # noqa: PLC0415

        if "widget" not in kwargs:
            choices = list(db_field.choices or [])
            kwargs["widget"] = Combo(choices=choices) if choices else ComboNullBoolean()
        return super().formfield_for_nullboolean_field(db_field, request, **kwargs)  # type: ignore[misc]


def confirm_dialog(  # noqa: PLR0913 - keyword-only options
    title: str | Promise,
    submit: str | Promise,
    *,
    description: str | Promise | None = None,
    form_class: Any = None,
    danger: bool = False,
    icon: str = "",
) -> Any:
    """Unfold's ActionDialog for @action(dialog=...), with the theme's two
    additions: the button's words (`submit`, required: never "Submit") and a
    red button for a destructive action (`danger=True`)."""
    dialog: dict[str, Any] = {"title": title, "form_submit_text": submit}
    if description is not None:
        dialog["description"] = description
    if form_class is not None:
        dialog["form_class"] = form_class
    if danger:
        dialog["variant"] = "danger"
        dialog["icon"] = icon or "alert"
    elif icon:
        dialog["icon"] = icon
    return dialog


def _without_param(url: str, name: str) -> str:
    """The URL without one query parameter (the rest and the fragment kept)."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit  # noqa: PLC0415

    parts = urlsplit(url)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                       if k != name])  # fmt: skip
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))
