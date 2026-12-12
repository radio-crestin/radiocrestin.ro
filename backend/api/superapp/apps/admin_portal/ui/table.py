"""The theme's data table (themes/dashboard/DESIGN_SYSTEM.md §10) for a list page: what each column is and what each
cell shows, so ui/admin/results.html draws it with the theme's rules.

Django's ChangeList keeps doing the work (columns, ordering, links, list_editable forms); `build(cl)` adds a kind
to every column, read from the field or the `@display` options:

- ``check``: the row's tick box (the admin has actions);
- ``key``: the column that links to the record (the first one, or `list_display_links`): weight 600, tabular
  figures, a real link, so a middle click opens a tab;
- ``status``: an `@display(label=...)` column, drawn as the theme's badge;
- ``number``: decimal, float and integer fields, `@display(formatting="price")`, or a method that returns a
  number: right-aligned, tabular;
- ``date``: date and time fields or values: "Feb 24, 10:44" this year, "Feb 24, 2025, 10:44" before
  (`short_date`), the full date and time on hover;
- ``bool``: yes/no icons; ``text``: everything else, on one line up to 300 px (an email 250) and then cut with an
  ellipsis, the whole text on hover (the key column too, unless it is a number).

One column is the table's primary one (`primary_index`: the record's name, a post's title): from 640 px it takes the
width the other columns leave, at least 10rem (less than the 300 px line it had: it makes no table scroll sideways),
and wraps to 2 lines (`ui_primary_lines`), the rest cut with "…" and the whole in the cell's title; so the table fills
the page and no empty band is left at its right. An admin names it with `ui_primary_column` (False: none, the row
menu's column takes the rest as before).

On a phone (< 640 px) the same rows become cards: the key and the status on top, the next two columns
(`role="fact"`) below, the rest hidden. Every row ends with its "…" button; its menu (`row_menus`) is built when it
opens (`row_menu_url`, ui/record_views.py row_menu), into the list's one menu.

Nothing here queries the database per row: values come from the rows the ChangeList fetched (with its
`list_select_related`), and the row menu's permission checks find the rows already fetched (UIChangeListMixin
.get_object).
"""

from __future__ import annotations

import datetime as dt
import decimal
import re
from html import unescape
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from django.contrib.admin.templatetags.admin_list import _coerce_field_name, result_hidden_fields
from django.contrib.admin.templatetags.admin_urls import add_preserved_filters
from django.contrib.admin.utils import label_for_field, lookup_field, quote
from django.core.exceptions import FieldDoesNotExist, ObjectDoesNotExist
from django.db import models
from django.template.loader import render_to_string
from django.urls import NoReverseMatch, reverse
from django.utils import formats, timezone
from django.utils.html import conditional_escape, format_html, strip_tags
from django.utils.safestring import SafeString, mark_safe
from django.utils.text import capfirst
from django.utils.translation import gettext as _
from unfold.templatetags.unfold_list import result_headers
from unfold.utils import display_for_dropdown, display_for_field, display_for_header, display_for_value

from superapp.apps.admin_portal.ui import status
from superapp.apps.admin_portal.widgets.rich_text import plain_text, shows_rich_text

if TYPE_CHECKING:
    from django.contrib.admin.views.main import ChangeList
    from django.http import HttpRequest

    from superapp.apps.admin_portal.ui.pages import MenuItem

CHECK, KEY, STATUS, NUMBER, DATE, BOOL, TEXT = "check", "key", "status", "number", "date", "bool", "text"
# Columns whose value decides their kind (a method without @display options): read from the first row that has one.
AUTO = "auto"
# Facts shown under the key on a phone card.
PHONE_FACTS = 2
FACT_KINDS = (TEXT, DATE, NUMBER, BOOL)
YEAR = re.compile(r"^[Yy][-/.\s]*|[\s,]*(?<!\\)[Yy]\b")


@dataclass(frozen=True)
class Column:
    """One column of the table and its header."""

    name: str
    label: str
    kind: str
    role: str = ""  # key | status | fact | "" (hidden on a phone card)
    sortable: bool = False
    sorted: bool = False
    ascending: bool = False
    url_sort: str = ""
    html: SafeString | str = ""  # the header's own HTML (the select-all box)
    numeric: bool = False  # an amount or a count: right-aligned (also a key column such as "Amount")


@dataclass(frozen=True)
class Cell:
    html: SafeString | str
    kind: str
    name: str = ""  # its column's (Django's field-<name> class)
    role: str = ""
    title: str = ""  # the whole text, for a cell cut with an ellipsis
    tag: str = "td"
    empty: bool = False
    numeric: bool = False
    # A yes/no fact's column name: a phone card has no header, and a lone ✓ doesn't say what is true.
    label: str = ""


@dataclass
class Row:
    pk: Any
    url: str
    cells: list[Cell]
    menu: list[MenuItem] = field(default_factory=list)  # (the list's own menu: now loaded when it opens, menu_url)
    errors: Any = None  # list_editable: the row form's errors that belong to no field
    label: str = ""  # the record's name, for the "…" menu's label
    edit: str = ""  # its change view, for the hovered row's "Edit" (ui_row_edit), for whoever may change it
    actions: list[Any] = field(default_factory=list)  # (the record's object actions: loaded when it opens, menu_url)
    menu_url: str = ""  # where its "…" menu comes from when it opens (record_views.row_menu); "" for none


@dataclass
class Table:
    columns: list[Column]
    rows: list[Row]
    hidden_fields: list[Any] = field(default_factory=list)
    primary: int = -1  # the primary column's index (primary_index), -1 for none
    primary_lines: int = 2  # the lines its text wraps to before "…" (1-4)

    @property
    def has_check(self) -> bool:
        return any(column.kind == CHECK for column in self.columns)

    @property
    def sticky(self) -> int:
        """The first column after the tick box: it stays put while the table scrolls sideways."""
        return next((i for i, column in enumerate(self.columns) if column.kind != CHECK), -1)


def short_date(value: dt.date | dt.datetime | None) -> SafeString | str:
    """A date as table cells and the summary rail show it (DESIGN_SYSTEM.md §16): the active language's
    DATETIME_FORMAT / DATE_FORMAT (ui/formats: "10 Dec 2026, 23:59", German "10.12.2026, 23:59") without the year
    when it is this year in the active time zone ("10 Dec, 23:59", "10.12., 23:59"), in a <time> with the full
    date on hover."""
    if value is None:
        return ""
    is_time = isinstance(value, dt.datetime)
    local = timezone.template_localtime(value) if is_time else value
    full = formats.date_format(local, formats.get_format("DATETIME_FORMAT" if is_time else "DATE_FORMAT"))
    return format_html('<time datetime="{}" title="{}">{}</time>', value.isoformat(), full, short_text(value))


def short_text(value: dt.date | dt.datetime | None, today: dt.date | None = None) -> str:
    """short_date's words alone ("10 Dec, 23:59", "10 Dec", "10 Dec 2025, 23:59"), for text that can't hold markup
    (an attribute, a title, a label)."""
    if value is None:
        return ""
    is_time = isinstance(value, dt.datetime)
    local = timezone.template_localtime(value) if is_time else value
    full_format = formats.get_format("DATETIME_FORMAT" if is_time else "DATE_FORMAT")
    this_year = (today or timezone.localdate()).year
    return formats.date_format(local, YEAR.sub("", full_format) if local.year == this_year else full_format)


def _model_field(cl: ChangeList, name: Any) -> models.Field[Any, Any] | None:
    if not isinstance(name, str):
        return None
    try:
        found = cl.lookup_opts.get_field(name)
    except FieldDoesNotExist:
        return None
    return found if isinstance(found, models.Field) else None


def _field_kind(found: models.Field[Any, Any]) -> str:
    if getattr(found, "flatchoices", None) or found.is_relation:
        return TEXT
    if isinstance(found, models.BooleanField):
        return BOOL
    if isinstance(found, models.DateField | models.TimeField):
        return DATE
    if isinstance(found, models.DecimalField | models.FloatField | models.IntegerField):
        return NUMBER
    return TEXT


def column_kind(cl: ChangeList, name: Any, *, is_link: bool) -> str:
    """What a column is (the module's docstring), from its field or its `@display` options."""
    if name == "action_checkbox":
        return CHECK
    if is_link:
        return KEY
    _label, attr = label_for_field(name, cl.model, model_admin=cl.model_admin, return_attr=True)
    if getattr(attr, "label", False):
        return STATUS
    found = _model_field(cl, name)
    if found is not None:
        return _field_kind(found)
    if getattr(attr, "boolean", False):
        return BOOL
    if getattr(attr, "formatting", None) == "price":
        return NUMBER
    if getattr(attr, "header", False) or getattr(attr, "dropdown", False):
        return TEXT
    return AUTO


NUMERIC_FIELDS = (models.DecimalField, models.FloatField, models.IntegerField)
AUTO_FIELDS = (models.AutoField, models.BigAutoField, models.SmallAutoField)


def is_numeric(cl: ChangeList, name: Any, kind: str) -> bool:
    """A column of amounts or counts (right-aligned): a number column, or a key column whose field,
    `@display(ordering=)` field or `formatting="price"` is a number ("Amount" first, as Stripe's payments). An ID is no
    amount."""
    if kind == NUMBER:
        return True
    if kind != KEY or not isinstance(name, str):
        return False
    attr = getattr(cl.model_admin, name, None)
    if getattr(attr, "formatting", None) == "price":
        return True
    for field_name in (name, str(getattr(attr, "admin_order_field", "") or "").lstrip("-")):
        found = _model_field(cl, field_name)
        if isinstance(found, NUMERIC_FIELDS) and not isinstance(found, AUTO_FIELDS):
            return not found.is_relation and not getattr(found, "flatchoices", None)
    return False


def _value_kind(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return AUTO
    if isinstance(value, dt.date | dt.time):
        return DATE
    if isinstance(value, int | float | decimal.Decimal):
        return NUMBER
    return TEXT


def _links(cl: ChangeList) -> list[bool]:
    """Which columns link to the record, as Django's items_for_result decides it."""
    found, first = [], True
    for name in cl.list_display:
        if name == "action_checkbox" or cl.list_display_links is None:
            found.append(False)
            continue
        is_link = (first and not cl.list_display_links) or name in cl.list_display_links
        if is_link:
            first = False
        found.append(bool(is_link))
    return found


def status_index(cl: ChangeList, kinds: list[str]) -> int | None:
    """The status column: the admin's `ui_status_column`, else the first `@display(label=...)` one."""
    wanted = getattr(cl.model_admin, "ui_status_column", None)
    for index, name in enumerate(cl.list_display):
        if (wanted and name == wanted) or (not wanted and kinds[index] == STATUS):
            return index
    return None


def _roles(kinds: list[str], status_at: int | None, shown_facts: int = PHONE_FACTS) -> list[str]:
    """A phone card's parts: the key, the status, then two facts (the admin's `ui_card_facts`)."""
    roles, facts = [], 0
    for index, kind in enumerate(kinds):
        if kind == KEY:
            roles.append("key")
        elif index == status_at:
            roles.append("status")
        elif kind in FACT_KINDS and facts < shown_facts:
            facts += 1
            roles.append("fact")
        else:
            roles.append("")
    return roles


def _cell_html(cl: ChangeList, result: Any, name: Any, kind: str) -> tuple[SafeString | str, bool, Any]:
    """A cell's HTML, whether it is empty, and its raw value (Django's items_for_result, with the theme's dates)."""
    admin = cl.model_admin
    empty = admin.get_empty_value_display()
    try:
        found, attr, value = lookup_field(name, result, admin)
    except ObjectDoesNotExist:
        return empty, True, None
    empty = getattr(attr, "empty_value_display", empty)
    if name == "action_checkbox":
        return value, False, None
    if value is None or value == "":
        return empty, True, value
    if found is None or found.auto_created:
        if getattr(attr, "label", False):
            return status.badge(admin, value, attr.label, empty), False, value
        if getattr(attr, "dropdown", False):
            return display_for_dropdown(result, name, value, empty), False, value
        if getattr(attr, "header", False):
            return display_for_header(value, empty), False, value
        if isinstance(value, dt.date) and not getattr(attr, "boolean", False):
            return short_date(value), False, value
        return display_for_value(value, empty, getattr(attr, "boolean", False)), False, value
    if isinstance(found.remote_field, models.ManyToOneRel):
        related = getattr(result, found.name)
        return (empty, True, None) if related is None else (str(related), False, related)
    if isinstance(found, models.DateField) and not getattr(found, "flatchoices", None):
        return short_date(value), False, value
    if shows_rich_text(admin, found):
        return plain_text(str(value), lines=True), False, value
    return display_for_field(value, found, empty), False, value


def _clipped(html: Any) -> tuple[SafeString, str]:
    """Long text stopped at Stripe's width with "…" (an email at 250 px, other text at 300), and all of it for the
    cell's title."""
    # unescape: the title is escaped again when drawn ("Rivers &amp; Robots" would show its entity).
    text = (unescape(strip_tags(html)) if isinstance(html, SafeString) else str(html)).strip()
    email = "@" in text and " " not in text
    return format_html('<span class="el-dt-clip{}">{}</span>', " is-email" if email else "", html), text


def _key_link(cl: ChangeList, result: Any, shown: Any) -> tuple[SafeString | str, str]:
    """The key cell's link to the record (a real link: middle click opens a tab), and its URL."""
    try:
        url = cl.url_for_result(result)
    except NoReverseMatch:
        return shown, ""
    url = add_preserved_filters({"preserved_filters": cl.preserved_filters, "opts": cl.opts}, url)
    popup = ""
    if cl.is_popup:
        value = result.serializable_value(str(cl.to_field) if cl.to_field else cl.lookup_opts.pk.attname)
        popup = format_html(' data-popup-opener="{}"', value)
    return format_html('<a class="el-dt-link" href="{}" data-row-link{}>{}</a>', url, popup, shown), url


def _editable(form: Any, cl: ChangeList, name: Any) -> SafeString | None:
    """A list_editable column's field with its errors, or None."""
    if not form or name not in form.fields:
        return None
    if name == cl.model._meta.pk.name and form[name].is_hidden:
        return None
    bound = form[name]
    errors = render_to_string("unfold/helpers/form_errors.html", {"errors": bound.errors})
    return format_html("{}{}", bound, mark_safe(errors))  # noqa: S308 - rendered by a template (escaped there)


def _headers(cl: ChangeList, kinds: list[str], roles: list[str]) -> list[Column]:
    columns = []
    for index, header in enumerate(result_headers(cl)):
        name = cl.list_display[index]
        columns.append(
            Column(
                numeric=is_numeric(cl, name, kinds[index]),
                name=_coerce_field_name(name, index),
                label="" if kinds[index] == CHECK else capfirst(str(header["text"])),
                kind=kinds[index],
                role=roles[index],
                sortable=bool(header.get("sortable")),
                sorted=bool(header.get("sorted")),
                ascending=bool(header.get("ascending")),
                url_sort=str(header.get("url_primary", "")),
                html=header["text"] if kinds[index] == CHECK else "",
            )
        )
    return columns


def _resolve_auto(cl: ChangeList, kinds: list[str]) -> list[str]:
    """A method column without @display options takes the kind of its first value that says one."""
    resolved = list(kinds)
    for index, kind in enumerate(kinds):
        if kind != AUTO:
            continue
        for result in cl.result_list:
            try:
                _found, _attr, value = lookup_field(cl.list_display[index], result, cl.model_admin)
            except ObjectDoesNotExist:
                continue
            seen = _value_kind(value)
            if seen != AUTO:
                resolved[index] = seen
                break
        else:
            resolved[index] = TEXT
    return resolved


def primary_index(cl: ChangeList, kinds: list[str]) -> int:
    """The column that takes the width the others leave: the admin's `ui_primary_column` (a list_display name; False:
    none), else the key column when its value is text (not an ID, a number, a date or yes/no), else the first text
    column; -1 for none."""
    wanted = getattr(cl.model_admin, "ui_primary_column", None)
    names = [str(name) for name in cl.list_display]
    if wanted is False:
        return -1
    if wanted:
        return names.index(str(wanted)) if str(wanted) in names else -1
    for index, kind in enumerate(kinds):
        if kind == KEY and column_kind(cl, cl.list_display[index], is_link=False) in (TEXT, AUTO):
            return index
    return next((index for index, kind in enumerate(kinds) if kind == TEXT), -1)


def build(cl: ChangeList) -> Table:
    """The table of a ChangeList page: its columns (kind, header, sorting) and its rows (cells, link, menu)."""
    links = _links(cl)
    kinds = _resolve_auto(cl, [column_kind(cl, n, is_link=link) for n, link in zip(cl.list_display, links, strict=True)])
    # radiocrestin.ro: an admin may show fewer facts on a phone card (`ui_card_facts`); for upstream.
    roles = _roles(kinds, status_index(cl, kinds), getattr(cl.model_admin, "ui_card_facts", PHONE_FACTS))
    columns = _headers(cl, kinds, roles)
    request = getattr(cl, "request", None)
    forms_by_row = list(cl.formset.forms) if getattr(cl, "formset", None) else [None] * len(cl.result_list)
    rows = []
    for result, form in zip(cl.result_list, forms_by_row, strict=False):
        cells, url = [], ""
        for index, name in enumerate(cl.list_display):
            html, empty, value = _cell_html(cl, result, name, kinds[index])
            editable = _editable(form, cl, name)
            title = ""
            if empty:
                html = format_html('<span class="el-dt-empty">{}</span>', html)
            if editable is not None:
                html, empty = editable, False
            elif links[index]:
                if not columns[index].numeric and not empty:
                    html, title = _clipped(html)
                html, url = _key_link(cl, result, html)
            elif kinds[index] == TEXT and not empty:
                html, title = _clipped(html)
            cells.append(
                Cell(
                    html=conditional_escape(html),
                    kind=kinds[index],
                    name=columns[index].name,
                    role=roles[index],
                    title=title,
                    tag="th" if links[index] else "td",
                    empty=empty,
                    numeric=columns[index].numeric,
                    label=str(columns[index].label) if kinds[index] == BOOL and roles[index] == "fact" else "",
                )
            )
        rows.append(
            Row(
                pk=result.pk,
                url=url,
                cells=cells,
                menu_url=row_menu_url(cl, request, result),
                errors=form.non_field_errors() if form is not None else None,
                label=str(result),
                edit=row_edit(cl, request, result, url),
            )
        )
    lines = getattr(cl.model_admin, "ui_primary_lines", 2)
    return Table(
        columns=columns, rows=rows, hidden_fields=list(result_hidden_fields(cl)), primary=primary_index(cl, kinds),
        primary_lines=lines if lines in (1, 2, 3, 4) else 2,
    )


def row_menu_url(cl: ChangeList, request: HttpRequest | None, instance: Any) -> str:
    """Where a row's "…" menu comes from when it opens (one shared menu for the list, filled then: no menu per row
    in the page). "" when the admin turned the menu off (`ui_row_menu = False`) or has no such view."""
    admin = cl.model_admin
    if request is None or not getattr(admin, "ui_row_menu", True):
        return ""
    try:
        name = f"{admin.admin_site.name}:{cl.opts.app_label}_{cl.opts.model_name}_row_menu"
        return reverse(name, args=[quote(instance.pk)])
    except NoReverseMatch:
        return ""


def row_menus(cl: ChangeList, request: HttpRequest | None, instance: Any) -> dict[str, list[Any]]:
    """A row's "…": the record's object actions, the same as its page's "More actions" (ui/record_actions.py
    row_menu), for an admin that has them; else the list's own menu (row_menu below)."""
    if request is None:
        return {}
    admin = cl.model_admin
    if hasattr(admin, "get_object_actions"):
        from superapp.apps.admin_portal.ui import record_actions  # noqa: PLC0415

        return {"actions": record_actions.row_menu(admin, request, instance)}
    return {"menu": row_menu(cl, request, instance)}


def row_edit(cl: ChangeList, request: HttpRequest | None, instance: Any, url: str) -> str:
    """The hovered row's "Edit": the record's edit form (`?_edit=1`, in the drawer over the list: ui/containers.py),
    for whoever may change the record; "" otherwise or with `ui_row_edit = False`."""
    from superapp.apps.admin_portal.ui.containers import EDIT_VAR  # noqa: PLC0415

    admin = cl.model_admin
    if not url or request is None or cl.is_popup or not getattr(admin, "ui_row_edit", True) or cl.list_editable:
        return ""
    if not admin.has_change_permission(request, instance):
        return ""
    return f"{url}{'&' if '?' in url else '?'}{EDIT_VAR}=1"


def row_menu(cl: ChangeList, request: HttpRequest | None, instance: Any) -> list[MenuItem]:
    """A row's "…" menu (DESIGN_SYSTEM.md §10): Open, the admin's `actions_row` (else its `actions_detail`, as on
    the record page), Copy ID, History (`ui_history_label` names it, e.g. "Log"), then the destructive ones (red)
    and Delete (in its dialog) for whoever may delete the row. `ui_row_menu = False` turns it off."""
    from superapp.apps.admin_portal.ui.admin import action_nav, dialog_attrs  # noqa: PLC0415
    from superapp.apps.admin_portal.ui.pages import MenuItem  # noqa: PLC0415

    admin = cl.model_admin
    if not getattr(admin, "ui_row_menu", True) or instance is None or request is None:
        return []
    opts = cl.opts

    def url(name: str) -> str:
        try:
            return reverse(f"{admin.admin_site.name}:{opts.app_label}_{opts.model_name}_{name}", args=[instance.pk])
        except NoReverseMatch:
            return ""

    known = getattr(request, "_ui_objects", None)
    if known is None:
        known = request._ui_objects = {}  # type: ignore[attr-defined]
    known[(admin.model, str(instance.pk), None)] = instance  # admin.get_object finds it
    row = bool(getattr(admin, "actions_row", ()))
    provided = admin.actions_row if row else getattr(admin, "actions_detail", ())
    buttons, menu = action_nav(admin, request, provided, instance.pk, row=row)
    actions = [
        MenuItem(b.label, href=b.href, icon=b.icon, attrs=b.attrs, danger="danger" in b.css, post=b.post, token=b.token)
        for b in buttons
    ] + [m for m in menu if not m.separator]
    safe = [item for item in actions if not item.danger]
    destructive = [item for item in actions if item.danger]
    delete = url("delete")
    if delete and admin.has_delete_permission(request, instance):
        destructive.append(MenuItem(_("Delete"), href=delete, icon="trash", danger=True, attrs=dialog_attrs(delete)))
    items = [MenuItem(_("Open"), href=url("change"), icon="arrow")]
    if safe:
        items += [MenuItem(separator=True), *safe]
    items += [MenuItem(separator=True), copy_id_item(instance.pk)]
    history = url("history")
    if history:
        label = getattr(admin, "ui_history_label", None) or _("History")
        items.append(MenuItem(str(label), href=history, icon="history"))
    if destructive:
        items += [MenuItem(separator=True), *destructive]
    return items


def copy_id_item(pk: Any) -> MenuItem:
    """"Copy ID": copies the record's key (js/components/copy.js)."""
    from superapp.apps.admin_portal.ui.pages import MenuItem  # noqa: PLC0415

    return MenuItem(_("Copy ID"), icon="clipboard", hint=str(pk), attrs={"data-copy": str(pk), "data-copied": _("Copied")})
