"""List pages on Django's ChangeList (README.md "Build a list"): the
theme's list page for any ModelAdmin that sets `ui_list = True`.

Django keeps doing the work (search_fields, list_filter, ordering, actions,
permissions, site scoping through the admin's queryset); the theme adds the
page header with the add button and the "…" menu (Import / Export), status
tabs with counts (`ui_quick_filters`, one query for all counts), filter
chips, a floating bulk bar, a pager with 25/50/100 rows, rows that open the
record's page, an optional quick look (`?look=<pk>`), and an empty state that
says what to do. Every state is in the URL; the results are a partial
(`ui-results`), so search, tabs, sorting and paging swap only the table.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from django.contrib.admin.utils import unquote
from django.contrib.admin.views.main import ChangeList
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.urls import NoReverseMatch, reverse
from django.utils.safestring import mark_safe
from django.utils.text import capfirst
from django.utils.translation import gettext as _
from unfold.admin import checkbox as _unfold_checkbox
from unfold.decorators import display

from superapp.apps.admin_portal.ui import policy
from superapp.apps.admin_portal.ui.htmx import is_htmx
from superapp.apps.admin_portal.ui.numbers import plain_number
from superapp.apps.admin_portal.ui.pages import Action, Crumb, MenuItem, PageHeader

if TYPE_CHECKING:
    from collections.abc import Sequence

    from django import forms
    from django.db.models import Model, QuerySet
    from django.http import HttpRequest, HttpResponse
    from django.utils.functional import Promise
    from django.utils.safestring import SafeString

    from superapp.apps.admin_portal.ui.pages import QuickFilter

PER_VAR, VIEW_VAR, LOOK_VAR = "per", "view", "look"
UI_PARAMS = (PER_VAR, VIEW_VAR, LOOK_VAR)
# ChangeList(request, model, list_display, list_display_links, list_filter,
# date_hierarchy, search_fields, list_select_related, list_per_page, ...,
# model_admin, ...): the positions of the two we read.
PER_PAGE_ARG, ADMIN_ARG = 7, 10


def _q(quick: QuickFilter) -> Any:
    """A tab's condition: a Q, or a callable that makes one (for "now")."""
    return quick.q() if callable(quick.q) else quick.q


class UIChangeList(ChangeList):
    """Django's ChangeList plus the theme's URL state: rows per page
    (`per`), the status tab (`view`) and the quick look (`look`)."""

    def __init__(self, request: HttpRequest, *args: Any, **kwargs: Any) -> None:
        # Django passes everything positionally (ModelAdmin.get_changelist_instance).
        model_admin = args[ADMIN_ARG] if len(args) > ADMIN_ARG else kwargs.get("model_admin")
        choices = getattr(model_admin, "ui_per_page_choices", (25, 50, 100))
        per = request.GET.get(PER_VAR, "")
        number = plain_number(per)
        self.ui_per = number if number in choices else None
        if self.ui_per is not None:
            if len(args) > PER_PAGE_ARG:
                args = (*args[:PER_PAGE_ARG], self.ui_per, *args[PER_PAGE_ARG + 1 :])
            else:
                kwargs["list_per_page"] = self.ui_per
        quick = list(getattr(model_admin, "ui_quick_filters", ()) or ())
        # No tab asked for: the list's default tab (e.g. "Open"), if it has one.
        wanted = request.GET.get(VIEW_VAR, "") or getattr(model_admin, "ui_default_view", "")
        self.ui_view: QuickFilter | None = next((f for f in quick if f.id == wanted), None)
        self.ui_base_queryset: QuerySet[Any] | None = None
        super().__init__(request, *args, **kwargs)

    def get_filters_params(self, params: Any = None) -> Any:
        found = super().get_filters_params(params)
        for name in UI_PARAMS:
            found.pop(name, None)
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

    # ---------------------------------------------------------------- views
    def ui_tabs(self) -> list[dict[str, Any]]:
        """The status tabs with their counts: "All" first; one query a page
        (the tabs and the "More" menu share it)."""
        known: list[dict[str, Any]] | None = getattr(self, "_ui_tabs", None)
        if known is None:
            known = self._ui_tabs = self._count_tabs()
        return known

    def _count_tabs(self) -> list[dict[str, Any]]:
        quick: Sequence[QuickFilter] = getattr(self.model_admin, "ui_quick_filters", ()) or ()
        if not quick:
            return []
        base = self.ui_base_queryset if self.ui_base_queryset is not None else self.queryset
        apart = getattr(self.model_admin, "ui_apart_q", None)
        kept = ~apart if apart is not None else Q()
        per_tab = {
            f"ui_{index}": Count("pk", filter=_q(f) if f.apart else kept & (_q(f) or Q()))
            for index, f in enumerate(quick)
        }
        counts = base.order_by().aggregate(ui_all=Count("pk", filter=kept), **per_tab)
        current = self.ui_view.id if self.ui_view else ""
        default = getattr(self.model_admin, "ui_default_view", "")
        tabs = []
        all_tab = getattr(self.model_admin, "ui_all_tab", True)
        if all_tab:
            tabs.append({
                "id": "",
                "label": _("All"),
                "count": counts["ui_all"],
                "href": self.get_query_string(
                    {VIEW_VAR: "all"} if default else {},
                    remove=["p", LOOK_VAR] + ([] if default else [VIEW_VAR]),
                ),
                "current": current == "",
            })  # fmt: skip
        tabs += [
            {
                "id": f.id,
                "label": f.label,
                "count": counts[f"ui_{index}"],
                "href": self.get_query_string({VIEW_VAR: f.id}, remove=["p", LOOK_VAR]),
                "current": current == f.id,
                # Under "More", unless it is the tab being shown.
                "more": f.more and current != f.id,
            }
            for index, f in enumerate(quick)
        ]
        if all_tab == "last" and tabs:
            tabs.append(tabs.pop(0))  # the list's own tabs first (Approvals: "Waiting for you")
        return tabs

    def ui_filtered(self) -> bool:
        """Narrowed by the person (filters, search, a tab other than the
        default one): an empty result then says "Nothing matches"."""
        default = getattr(self.model_admin, "ui_default_view", "")
        tab = self.ui_view is not None and self.ui_view.id != default
        return bool(self.has_active_filters or self.query or tab)

    def ui_more_tabs(self) -> list[Any]:
        """The "More" tabs as menu items (label with its count)."""
        return [
            MenuItem(f"{tab['label']} ({tab['count']})", href=tab["href"]) for tab in self.ui_tabs() if tab.get("more")
        ]

    def ui_chips(self) -> list[dict[str, Any]]:
        """One chip per active filter: its title, the chosen values, and the
        link that removes it."""
        chips = []
        for spec in self.filter_specs:
            names = [str(name) for name in spec.expected_parameters() if name]
            if not any(name in self.params for name in names):
                continue
            chosen = [
                str(choice.get("display"))
                for choice in spec.choices(self)
                if choice.get("selected") and choice.get("query_string") != "?"
                and str(choice.get("display")) != str(_("All"))
            ]  # fmt: skip
            if not chosen:  # from the URL: one value or several, a choice's label
                labels = dict(getattr(getattr(spec, "field", None), "flatchoices", None) or [])
                labels.update((str(k), v) for k, v in getattr(spec, "lookup_choices", None) or [])
                for name in names:
                    values = self.params.get(name, [])
                    for value in [values] if isinstance(values, str) else values:
                        if value:
                            chosen.append(str(labels.get(value, value)))
            chips.append(
                {
                    "title": capfirst(str(spec.title)),
                    "values": ", ".join(c for c in chosen if c),
                    "remove": self.get_query_string(remove=[*names, "p"]),
                }
            )
        return chips

    def ui_clear_filters(self) -> str:
        names = [str(n) for spec in self.filter_specs for n in spec.expected_parameters() if n]
        return self.get_query_string(remove=[*names, "p", "q"])

    def ui_pages(self) -> list[int | str]:
        if self.paginator.num_pages <= 1:
            return []
        return list(self.paginator.get_elided_page_range(self.page_num, on_each_side=2, on_ends=1))

    def ui_range(self) -> tuple[int, int]:
        start = (self.page_num - 1) * self.list_per_page + 1 if self.result_count else 0
        return start, min(self.result_count, self.page_num * self.list_per_page)


class UIChangeListMixin:
    """Mix into a ModelAdmin (SuperAppModelAdmin does): the theme's list page, unless `ui_list = False` or the
    admin needs Unfold's own (ui/policy.py).

    ui_summary            one plain sentence under the title (or get_ui_summary)
    ui_quick_filters      [QuickFilter(id, label, q=Q(...))]: the status tabs
    ui_add_label          the add button's words ("Add order")
    ui_quick_look         a template for the quick look (context: obj, model_admin)
    ui_danger_actions     names of bulk actions shown in red, after a separator
    ui_per_page_choices   rows per page (25, 50, 100)
    ui_row_link           rows open the record's page (True)
    ui_live               seconds: the rows refresh themselves (not while rows are ticked)
    ui_default_view       the tab shown when none is asked for (its id); "All" is ?view=all
    ui_all_tab            show the "All" tab (True); "last": after the others
    ui_apart_q            rows only their own tab (QuickFilter(apart=True)) shows, e.g.
                          archived orders: "All" and the other tabs leave them out
    get_ui_footer         a note under the table (e.g. what the list leaves out)
    get_ui_menu           more entries for the "…" menu (before Import / Export)
    get_ui_callout        a note above the table with its one fix
    ui_exchange_dialogs   False: Import and Export open django-import-export's pages
    """

    ui_list: ClassVar[bool | None] = None  # None: the theme's list unless the admin needs Unfold's (ui/policy.py)
    ui_summary: ClassVar[str | Promise | None] = None
    ui_quick_filters: ClassVar[Sequence[QuickFilter]] = ()
    ui_add_label: ClassVar[str | Promise | None] = None
    ui_quick_look: ClassVar[str | None] = None
    ui_danger_actions: ClassVar[frozenset[str]] = frozenset()
    ui_per_page_choices: ClassVar[tuple[int, ...]] = (25, 50, 100)
    ui_row_link: ClassVar[bool] = True
    ui_live: ClassVar[int | None] = None
    ui_default_view: ClassVar[str] = ""
    ui_apart_q: ClassVar[Q | None] = None
    ui_all_tab: ClassVar[bool | str] = True
    # Lists can be swapped in by boosted navigation (no load-time widgets).
    ui_boost: ClassVar[bool] = True
    # Import and export open in dialogs over the list, each step a page when opened directly (ui/data_exchange.py).
    # None: on with the theme's list unless the admin has an import or export template of its own (ui/policy.py).
    ui_exchange_dialogs: bool | None = None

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
        return super().get_object(request, object_id, from_field)  # type: ignore[misc]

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

    def get_ui_callout(self, request: HttpRequest) -> dict[str, Any] | None:
        """A note above the table (one problem, one fix): {"tone", "icon",
        "text", "action": Action or None}."""
        return None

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

    def ui_list_context(self, request: HttpRequest, cl: UIChangeList) -> dict[str, Any]:
        add = None
        if self.has_add_permission(request):  # type: ignore[attr-defined]
            label = self.ui_add_label or _("Add %(name)s") % {"name": self.opts.verbose_name}
            attrs = dict(getattr(self, "ui_add_attrs", dict)())  # the add dialog
            attrs["data-ui-primary"] = ""
            add = Action(
                label, href=self._ui_url("add"), icon="plus", variant="primary", kbd="N",
                attrs=attrs,
            )  # fmt: skip
        menu = list(self.get_ui_menu(request))
        if getattr(self, "has_import_permission", lambda r: False)(request):
            url = self._ui_url("import")
            attrs = dialog_attrs(url) if self.ui_exchange_dialogs else {}
            menu.append(MenuItem(_("Import"), href=url, icon="upload", attrs=attrs))
        if getattr(self, "has_export_permission", lambda r: False)(request):
            # The export covers this view: its search, filters and tab.
            params = request.GET.copy()
            for name in ("p", LOOK_VAR):
                params.pop(name, None)
            url = self._ui_url("export") + (f"?{params.urlencode()}" if params else "")
            attrs = dialog_attrs(url) if self.ui_exchange_dialogs else {}
            menu.append(MenuItem(_("Export"), href=url, icon="download", attrs=attrs))
        actions = []
        for name, (_func, _name, description) in (self.get_actions(request) or {}).items():  # type: ignore[attr-defined]
            actions.append(
                {"name": name, "label": capfirst(str(description) % {
                    "verbose_name_plural": self.opts.verbose_name_plural,
                    "verbose_name": self.opts.verbose_name,
                }), "danger": name in self.ui_danger_actions}
            )  # fmt: skip
        actions.sort(key=lambda action: action["danger"])
        look = None
        look_pk = request.GET.get(LOOK_VAR)
        if self.ui_quick_look and look_pk:
            try:
                look = self.get_queryset(request).filter(pk=look_pk).first()  # type: ignore[attr-defined]
            except (ValueError, ValidationError):
                look = None  # not a key of this table: no quick look
        return {
            "ui_page": PageHeader(
                title=capfirst(self.opts.verbose_name_plural),
                summary=self.get_ui_summary(request, cl),
                primary=add,
                actions=self.get_ui_actions(request),
                live=self.ui_live,
            ),
            "ui_footer": self.get_ui_footer(request),
            "ui_callout": self.get_ui_callout(request),
            "ui_live": self.ui_live,
            "ui_menu": menu,
            "ui_bulk_actions": actions,
            "ui_look_obj": look,
            "ui_look_template": self.ui_quick_look,
            "ui_per_choices": [
                {
                    "n": n,
                    "href": cl.get_query_string({PER_VAR: n}, remove=["p"]),
                    "current": n == cl.list_per_page,
                }
                for n in self.ui_per_page_choices
            ],
        }

    def changelist_view(self, request: HttpRequest, extra_context: dict[str, Any] | None = None) -> HttpResponse:
        response: HttpResponse = super().changelist_view(request, extra_context)  # type: ignore[misc]
        context = getattr(response, "context_data", None)
        if self.ui_list and isinstance(context, dict) and isinstance(context.get("cl"), UIChangeList):
            context.update(self.ui_list_context(request, context["cl"]))
        return response


class UIDetailMixin:
    """A record's page on Django's change form (README.md "Build a record
    page"), for every admin (`ui_detail = False` keeps Unfold's plain form,
    only for a page that truly needs one). Each fieldset is a card that edits in
    place (Edit -> Save / Cancel in its head; a card of read-only fields has
    no Edit); the page stays one Django form, so saving is Django's own
    (validation, save_model, history, audit). With htmx a card's Save swaps
    only the page's content (`ui-detail`), and a card with errors opens in
    edit mode.

    get_ui_details(request, obj)    [DetailRow]: the "Details" column on the right
    ui_details                      field names for it (instead of the method)
    get_ui_next_step(request, obj)  NextStep: the one thing to do, on top
    get_ui_detail_title(request, obj)    the record's name (default str(obj))
    get_ui_detail_summary(request, obj)  one plain sentence under the title
    get_ui_detail_badges(request, obj)   [(tone, text)]: pills after the name
    get_ui_detail_status(request, obj)   HTML on the right of the header, before
                                    the actions (a record's health)
    get_ui_detail_crumbs(request, obj)   [Crumb] above the title (default: the list)
    get_ui_cards(request, obj)      [DetailCard]: cards of the admin's own HTML
                                    between the fieldsets' cards or on the right
    ui_card_templates               {fieldset title: template}: a card of its own
                                    rows (same Edit / Save / Cancel)
    ui_card_after                   {fieldset title: template}: more under a card's
                                    rows (e.g. a check's result), in both modes
    ui_card_swap                    False: a Save reloads the page fully (for
                                    fieldsets with Django's own JS widgets)
    A fieldset with `"classes": ("ui-aside",)` is a card on the right.
    """

    ui_detail: ClassVar[bool | None] = None  # None: the theme's record page unless the admin needs Unfold's
    ui_details: ClassVar[Sequence[str]] = ()
    # A fieldset drawn by the admin's own template instead of edit_card.html
    # (by its title): the same Edit / Save / Cancel, rows of its own.
    ui_card_templates: ClassVar[dict[Any, str]] = {}
    # More under a fieldset card's rows (by its title), in read and edit mode.
    ui_card_after: ClassVar[dict[Any, str]] = {}
    ui_card_swap: ClassVar[bool] = True

    model: type[Model]
    opts: Any

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.ui_detail is None:
            self.ui_detail = policy.wants_detail(self)
        if self.ui_detail:
            self.change_form_template = "ui/admin/detail_form.html"
            # Leaving a record page drops its half-done edits (no "unsaved" prompt).
            self.warn_unsaved_form = False
        # Deleting asks in a red dialog over the record (a page when opened
        # directly); the history is the theme's list of what happened.
        if not policy.own(self, "delete_confirmation_template"):
            self.delete_confirmation_template = "ui/admin/delete.html"
        if not policy.own(self, "object_history_template"):
            self.object_history_template = "ui/admin/history.html"

    def get_ui_detail_title(self, request: HttpRequest, obj: Any) -> str:
        """The record's name in the header (default: str(obj))."""
        return str(obj)

    def get_ui_detail_summary(self, request: HttpRequest, obj: Any) -> str | Promise | None:
        return None

    def get_ui_next_step(self, request: HttpRequest, obj: Any) -> Any:
        return None

    def get_ui_detail_badges(self, request: HttpRequest, obj: Any) -> list[tuple[str, Any]]:
        """Pills after the record's name: [(tone, text)], e.g. ("bad", "Offline")."""
        return []

    def get_ui_detail_status(self, request: HttpRequest, obj: Any) -> str:
        """HTML on the right of the header, before the actions ("" = none)."""
        return ""

    def get_ui_detail_crumbs(self, request: HttpRequest, obj: Any) -> list[Any]:
        from superapp.apps.admin_portal.ui.pages import Crumb  # noqa: PLC0415

        return [Crumb(capfirst(self.opts.verbose_name_plural), self._ui_detail_url("changelist"))]

    def get_ui_cards(self, request: HttpRequest, obj: Any) -> list[Any]:
        """Cards of the admin's own HTML (ui.pages.DetailCard): read-only
        views like a record's hardware. `before` names the fieldset a card
        goes before ("" = after the last one); `aside` puts it on the right."""
        return []

    def get_ui_details(self, request: HttpRequest, obj: Any) -> list[Any]:
        from django.contrib.admin.utils import display_for_field, label_for_field, lookup_field  # noqa: PLC0415

        from superapp.apps.admin_portal.ui.pages import DetailRow  # noqa: PLC0415

        rows = []
        for name in self.ui_details:
            admin: Any = self
            field, _attr, value = lookup_field(name, obj, admin)
            label = label_for_field(name, self.model, admin)
            if isinstance(value, bool):
                shown: Any = _("Yes") if value else _("No")
            else:
                shown = display_for_field(value, field, "") if field is not None else value
            rows.append(DetailRow(capfirst(str(label)), shown if shown not in ("", None) else None))
        return rows

    def render_change_form(
        self, request: HttpRequest, context: dict[str, Any], *args: Any, **kwargs: Any
    ) -> HttpResponse:
        obj = context.get("original")
        if self.ui_detail and obj is not None:
            form = context["adminform"].form
            # ?edit=<n>: a page's next step can open card n for editing ("Pick one").
            wanted = request.GET.get("edit", "")
            open_card = wanted if plain_number(wanted) is not None else ""
            for index, fieldset in enumerate(context["adminform"], start=1):
                names = {f for line in fieldset for f in _line_names(line)}
                if form.errors and names & set(form.errors):
                    open_card = str(index)
                    break
            context.update(
                ui_page=PageHeader(
                    title=self.get_ui_detail_title(request, obj),
                    summary=self.get_ui_detail_summary(request, obj),
                    badges=self.get_ui_detail_badges(request, obj),  # type: ignore[arg-type]
                    crumbs=[*self.get_ui_detail_crumbs(request, obj), Crumb(str(obj))],
                ),
                ui_cards=self._ui_cards_by_place(request, obj, context["adminform"]),
                ui_aside_fieldsets=any("ui-aside" in (fieldset.classes or "") for fieldset in context["adminform"]),
                ui_card_templates={str(k): v for k, v in self.ui_card_templates.items()},
                ui_card_after={str(k): v for k, v in self.ui_card_after.items()},
                ui_details_rows=self.get_ui_details(request, obj),
                ui_next_step=self.get_ui_next_step(request, obj),
                ui_open_card=open_card,
                ui_card_swap=self.ui_card_swap and not policy.form_scripts(form),
                ui_detail_actions=self._ui_detail_actions(request, obj),
                ui_detail_status=self.get_ui_detail_status(request, obj),
            )
        return super().render_change_form(request, context, *args, **kwargs)  # type: ignore[misc, no-any-return]

    def _ui_detail_actions(self, request: HttpRequest, obj: Any) -> tuple[list[Any], list[Any]]:
        """The record's actions, and "Delete" (red, in a dialog) last in its
        "…" menu for whoever may delete it."""
        buttons, menu = action_nav(self, request, getattr(self, "actions_detail", ()), obj.pk)
        delete = self._ui_detail_url("delete", obj.pk)
        has_delete: Any = getattr(self, "has_delete_permission", None)
        if delete and has_delete is not None and has_delete(request, obj):
            if menu:
                menu.append(MenuItem(separator=True))
            menu.append(
                MenuItem(_("Delete"), href=delete, icon="trash", danger=True,
                         attrs=dialog_attrs(delete))
            )  # fmt: skip
        return buttons, menu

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
        response: HttpResponse = super().render_delete_form(request, context)  # type: ignore[misc]
        return response

    def history_view(
        self, request: HttpRequest, object_id: str, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        """What happened to the record, newest first (ui/admin/history.html):
        its audit events, and the admin's own log of edits."""
        obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]
        events = _history_events(request, self.opts, obj) if obj is not None else []
        page = None
        if obj is not None:
            back = self._ui_detail_url("change", obj.pk)
            page = PageHeader(
                title=_("History"),
                summary=_("Everything that happened to %(name)s, newest first.")
                % {"name": obj},
                crumbs=[*self.get_ui_detail_crumbs(request, obj), Crumb(str(obj), back),
                        Crumb(_("History"))],
            )  # fmt: skip
        context = {**(extra_context or {}), "ui_page": page, "ui_events": events}
        response: HttpResponse = super().history_view(request, object_id, context)  # type: ignore[misc]
        return response

    def _ui_cards_by_place(self, request: HttpRequest, obj: Any, adminform: Any) -> dict[str, Any]:
        """{"before": {fieldset number: [html]}, "end": [html], "aside": [html]}."""
        numbers = {str(fieldset.name or ""): str(index) for index, fieldset in enumerate(adminform, 1)}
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


def _line_names(line: Any) -> list[str]:
    """The field names of one fieldset line (Django's Fieldline)."""
    fields = line.fields if hasattr(line, "fields") else []
    return [name for name in fields if isinstance(name, str)]


ADD_PREVIEW_VAR = "ui_preview"


class UIAddDialogMixin:
    """Adding a record in a dialog over the list (README.md "Add dialogs"),
    as the theme's "Add an order". On for every admin.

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

    An admin with an add_view of its own (a change request form, ...) gets
    no dialog unless it sets ui_add_dialog = True or ui_add_form.

    The dialog posts to the add page itself: with the ModelForm it is
    Django's add_view (validation, save_model, history, audit, permissions);
    errors come back in the dialog. Opened directly (a new tab, no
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
        if obj is None and self.ui_add_dialog:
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
        from superapp.apps.admin_portal.ui.pages import Crumb  # noqa: PLC0415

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
            "ui_page": PageHeader(
                title=label,
                summary=self.ui_add_summary,
                crumbs=[Crumb(capfirst(self.opts.verbose_name_plural), _admin_url(self.opts, "changelist"))],
            ),
            "form": form,
        }

    def render_change_form(
        self, request: HttpRequest, context: dict[str, Any], *args: Any, **kwargs: Any
    ) -> HttpResponse:
        add = kwargs.get("add", args[0] if args else False)  # Django: (request, context, add, ...)
        if self.ui_add_dialog and add:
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
        from superapp.apps.admin_portal.sites import superapp_admin_site  # noqa: PLC0415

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
    changes something is a button that POSTs (utilities/post_actions.py)."""
    from django.middleware.csrf import get_token  # noqa: PLC0415
    from django.urls import reverse  # noqa: PLC0415
    from unfold.enums import ActionVariant  # noqa: PLC0415

    from superapp.apps.admin_portal.post_actions import runs_on_post  # noqa: PLC0415

    # As text, as the record page has it from its URL: Unfold links an action to its record only when the id is
    # truthy, and a list row's pk may be 0.
    object_id = None if object_id is None else str(object_id)
    allowed = model_admin.get_actions_row(request) if row else model_admin.get_actions_detail(request, object_id)
    navigation = model_admin._get_actions_navigation(provided, allowed, object_id)
    site = model_admin.admin_site.name
    posted = {
        reverse(f"{site}:{a.action_name}", args=(object_id,) if object_id is not None else ())
        for a in allowed
        if runs_on_post(a.method)
    }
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
    return buttons, menu


HISTORY_SHOWN = 100


def _history_events(request: HttpRequest, opts: Any, obj: Any) -> list[dict[str, Any]]:
    """A record's history: its audit events (what, by whom, when; the event's page for whoever may read the audit
    trail) and Django's log of edits made in the admin, newest first. Names are shown to whoever may read the audit
    trail (``admin_portal.view_auditevent``), "A person" to everyone else."""
    from django.contrib.admin.models import LogEntry  # noqa: PLC0415
    from django.contrib.contenttypes.models import ContentType  # noqa: PLC0415

    from superapp.apps.admin_portal.audit.models import AuditEvent  # noqa: PLC0415

    names = request.user.has_perm("admin_portal.view_auditevent")
    found: list[dict[str, Any]] = []
    audit = AuditEvent.objects.filter(object_type=opts.label_lower, object_id=str(obj.pk)).order_by("-at")[
        :HISTORY_SHOWN
    ]
    for event in audit:
        found.append({
            "what": event.action,
            "by": (event.actor_label if names else _("A person")) if event.actor_label else _("System"),
            "at": event.at,
            "href": _admin_url(AuditEvent._meta, "change", event.pk) if names else "",
            "icon": "history",
        })  # fmt: skip
    log = (
        LogEntry.objects.filter(content_type=ContentType.objects.get_for_model(obj), object_id=str(obj.pk))
        .select_related("user")
        .order_by("-action_time")[:HISTORY_SHOWN]
    )
    for entry in log:
        found.append({
            "what": entry.get_change_message() or str(entry),
            "by": str(entry.user) if names else _("A person"),
            "at": entry.action_time,
            "href": "",
            "icon": "edit",
        })  # fmt: skip
    found.sort(key=lambda e: e["at"], reverse=True)
    return found[:HISTORY_SHOWN]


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
        if "ui_add_dialog" in vars(klass) or "ui_add_form" in vars(klass):
            return False
        if "add_view" in vars(klass):
            return True
    return False


def look_attrs(obj: Any) -> dict[str, str]:
    """A record named on another page opens its quick look over that page
    (README.md "Lists"): the attributes for its link, whose href
    stays the record's page (Ctrl/⌘, Shift, Alt or the middle button open
    it as a page). {} when its admin has no quick look. The look is its
    list's (?look=<pk>, HX-Target modal-content); it keeps ?look in the
    address only on that list."""
    from superapp.apps.admin_portal.sites import superapp_admin_site  # noqa: PLC0415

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
    again below."): "x added." (get_ui_add_message), "Saved.", "x deleted."."""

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
        request._ui_say = _("%(name)s deleted.") % {"name": obj_display}  # type: ignore[attr-defined]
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
        from superapp.apps.admin_portal.ui.widgets import Combo  # noqa: PLC0415

        if self._ui_combo_ok(db_field, request, kwargs):
            kwargs["widget"] = Combo()
        return super().formfield_for_choice_field(db_field, request, **kwargs)  # type: ignore[misc]

    def formfield_for_foreignkey(self, db_field: Any, request: HttpRequest, **kwargs: Any) -> Any:
        from superapp.apps.admin_portal.ui.widgets import Combo  # noqa: PLC0415

        if self._ui_combo_ok(db_field, request, kwargs):
            kwargs["widget"] = Combo()
            kwargs.setdefault("empty_label", "")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)  # type: ignore[misc]

    def formfield_for_manytomany(self, db_field: Any, request: HttpRequest, **kwargs: Any) -> Any:
        from superapp.apps.admin_portal.ui.widgets import ComboMultiple  # noqa: PLC0415

        combo = self._ui_combo_ok(db_field, request, kwargs)
        if combo:
            kwargs["widget"] = ComboMultiple()
        formfield = super().formfield_for_manytomany(db_field, request, **kwargs)  # type: ignore[misc]
        if combo and formfield is not None:
            formfield.widget.attrs["class"] = "el-select"  # Unfold puts its select classes back
        return formfield

    def formfield_for_nullboolean_field(self, db_field: Any, request: HttpRequest, **kwargs: Any) -> Any:
        from superapp.apps.admin_portal.ui.widgets import Combo, ComboNullBoolean  # noqa: PLC0415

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
