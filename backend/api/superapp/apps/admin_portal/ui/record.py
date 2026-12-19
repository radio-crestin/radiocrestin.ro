"""A record's page in the theme (themes/dashboard/DESIGN_SYSTEM.md §8 Detail): what UIDetailMixin draws, read-only;
every change starts from a button that opens a container (ui/record_actions.py).

- `status_badge`: the record's status as the list shows it (the admin's `ui_status_column`, else its first
  `@display(label=...)` column), next to the title;
- `fieldset_modules`: each fieldset as a module of label / value rows, with a pencil that opens that fieldset's
  form (`?_fieldset=<slug>`) for whoever may change the record; `ui-aside` ones in the rail;
- `rail_rows`: the rail's "Details": the record's ID (mono, with copy), the admin's own rows (`ui_details` /
  get_ui_details), its timestamps (created / updated fields) and links to the records it belongs to (foreign keys
  whose admin is on the same site). Only fields the page shows this person (its fieldsets for the request), and
  only related records their admin lets this person view: nothing else is named;
- `inline_modules`, `related_modules`: each inline, and each reverse relation the admin names in `ui_related`, as a
  compact table (five rows, each a link with its "…"), "N results" to the related list filtered to this record and
  "+" to add one with this record filled in; a `ui_related` entry with `order_field` is an ordered list instead
  (every row, in its order, to drag into another; "Add <thing>" under it) and with `remove` rows can be ticked and
  removed (ui/related_lists.py);
- `metadata_rows`: a JSON field of keys and values the admin names (`ui_metadata_field`), when the page shows it;
- `time_html`: a date with a dotted underline and a popover of it in other time zones (`{% ui_time value %}`).

All of it reads the record the change view fetched (its foreign keys once each): nothing per row but what a table
of five rows asks (an ordered list's rows: one query, whatever their number).
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from django.contrib.admin.utils import display_for_field, display_for_value, flatten_fieldsets, label_for_field, lookup_field
from django.core.exceptions import FieldDoesNotExist, ObjectDoesNotExist
from django.db import models
from django.urls import NoReverseMatch, reverse
from django.utils import formats, timezone
from django.utils.html import format_html, strip_tags
from django.utils.text import capfirst, slugify
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from unfold.utils import display_for_label

from . import related_lists, status
from .pages import DetailRow
from .record_actions import edit_url
from .table import short_date
from ..widgets.rich_text import plain_text, shows_rich_text

if TYPE_CHECKING:
    from django.http import HttpRequest
    from django.utils.safestring import SafeString

# Field names that hold a record's timestamps (any DateTimeField with auto_now / auto_now_add counts too).
TIMESTAMPS = ("created", "created_at", "date_created", "updated", "updated_at", "modified", "modified_at", "date_joined")
# Rows a table module shows before "N results".
TABLE_ROWS = 5
INLINE_ROWS = TABLE_ROWS
# Columns a related table takes from its admin's list_display.
RELATED_COLUMNS = 4
# Record page requests that want the form instead (the containers' fragments, Unfold's form as a page).
EDIT_PARAMS = ("_edit", "_fieldset")


def wants_record_page(request: HttpRequest) -> bool:
    """The read-only record page: a plain GET (a POST, `?_edit`, `?_fieldset` or a container asks for the form)."""
    if request.method not in ("GET", "HEAD") or request.headers.get("X-UI-Container"):
        return False
    return not any(name in request.GET for name in EDIT_PARAMS)


def _status_column(model_admin: Any, request: HttpRequest) -> Any:
    """The list's status column: `ui_status_column`, else the first column drawn as a label; None when none."""
    wanted = getattr(model_admin, "ui_status_column", None)
    for name in model_admin.get_list_display(request):
        attr = getattr(model_admin, name, None) if isinstance(name, str) else name
        if (wanted and name == wanted) or (not wanted and getattr(attr, "label", False)):
            return name
    return None


def status_badge(model_admin: Any, request: HttpRequest, obj: Any) -> SafeString | str:
    """The record's status badge, from the list's status column; "" when the list has none."""
    name = _status_column(model_admin, request)
    if name is None:
        return ""
    try:
        _field, attr, value = lookup_field(name, obj, model_admin)
    except (AttributeError, ObjectDoesNotExist):
        return ""
    label = getattr(attr, "label", None)
    if value in (None, ""):
        return ""
    return status.badge(model_admin, value, label) if label else str(value)


def status_field(model_admin: Any, request: HttpRequest) -> str:
    """The model field the header's status badge shows (the status column: a field, or a display ordered by one);
    "" when none."""
    name = _status_column(model_admin, request)
    if isinstance(name, str) and _model_field_of(model_admin.model, name) is not None:
        return name
    attr = getattr(model_admin, name, None) if isinstance(name, str) else name
    order = getattr(attr, "admin_order_field", "")
    if isinstance(order, str) and "__" not in order and _model_field_of(model_admin.model, order) is not None:
        return order
    return ""


def _model_field_of(model: Any, name: str) -> Any:
    try:
        return model._meta.get_field(name)
    except FieldDoesNotExist:
        return None


def _admin_url(site_name: str, opts: Any, name: str, *args: Any) -> str:
    try:
        return reverse(f"{site_name}:{opts.app_label}_{opts.model_name}_{name}", args=args)
    except NoReverseMatch:
        return ""


def time_html(value: dt.datetime | dt.date | None) -> SafeString | str:
    """A date as the record page shows it ("11 Dec, 09:23"), with a dotted underline; a date and time also has a
    popover (record.js) with it in the project's time zone, in UTC and, where it differs, on the person's computer.
    In a template: `{% load ui_record %}{% ui_time value %}`."""
    if value is None:
        return ""
    if not isinstance(value, dt.datetime) or timezone.is_naive(value):
        return short_date(value)
    local = timezone.template_localtime(value)
    utc = value.astimezone(dt.UTC)
    zone = timezone.get_current_timezone_name()

    def row(label: str, at: dt.datetime) -> SafeString:
        time, day = formats.time_format(at, "TIME_FORMAT"), formats.date_format(at, "DATE_FORMAT")
        return format_html("<span>{}</span><span>{}</span><span>{}</span>", label, time, day)

    project = _("%(zone)s · Project") % {"zone": zone}
    rows = row(project, local) if zone == "UTC" else format_html("{}{}", row(project, local), row("UTC", utc))
    return format_html(
        '<time class="el-time" datetime="{}" tabindex="0">{}<span class="el-time-pop" hidden data-zone="{}"'
        ' data-browser="{}"><span class="el-time-title">{}</span>{}</span></time>',
        value.isoformat(),
        formats.date_format(local, short_format(local)),
        zone,
        _("Your computer"),
        _("Time conversion"),
        rows,
    )


def short_format(local: dt.date) -> str:
    """The language's DATETIME_FORMAT without the year when it is this year (as ui.table.short_date)."""
    from .table import YEAR  # noqa: PLC0415

    full_format = formats.get_format("DATETIME_FORMAT")
    return YEAR.sub("", full_format) if local.year == timezone.localdate().year else full_format


def shown_fields(model_admin: Any, request: HttpRequest, obj: Any) -> set[str]:
    """The fields the record's page shows this person: its fieldsets for this request (readonly fields included
    where the page draws them). A field the admin leaves out (`exclude`, not in fields or fieldsets) is none."""
    return set(flatten_fieldsets(model_admin.get_fieldsets(request, obj)))


def _timestamps(obj: Any, shown: set[str]) -> list[DetailRow]:
    rows = []
    for found in obj._meta.concrete_fields:
        if not isinstance(found, models.DateTimeField) or found.name not in shown:
            continue
        automatic = getattr(found, "auto_now", False) or getattr(found, "auto_now_add", False)
        if not automatic and found.name not in TIMESTAMPS:
            continue
        value = getattr(obj, found.attname, None)
        if isinstance(value, dt.datetime):
            rows.append(DetailRow(capfirst(str(found.verbose_name)), time_html(value)))
    return rows


def related_link(model_admin: Any, request: HttpRequest, related: Any) -> str:
    """The page of a related record, when its admin is on the same site and lets this person view it; else ""."""
    site = model_admin.admin_site
    related_admin = site._registry.get(type(related))
    if related_admin is None or not related_admin.has_view_permission(request, related):
        return ""
    return _admin_url(site.name, type(related)._meta, "change", related.pk)


def _related(model_admin: Any, request: HttpRequest, obj: Any, shown: set[str], labels: set[str]) -> list[DetailRow]:
    """Links to the records this one belongs to: foreign keys the page shows, whose admin is on the same site and
    lets this person view that record. Any other one has no row (its name would tell what they may not see)."""
    site = model_admin.admin_site
    rows = []
    for found in obj._meta.concrete_fields:
        if not isinstance(found, models.ForeignKey) or found.name not in shown:
            continue
        label = capfirst(str(found.verbose_name))
        if site._registry.get(found.related_model) is None or _key(label) in labels:
            continue
        if getattr(obj, found.attname, None) is None:
            continue
        related = getattr(obj, found.name)
        href = related_link(model_admin, request, related)
        if href:
            rows.append(DetailRow(label, str(related), href=href))
    return rows


def own_id(rows: list[DetailRow]) -> Any:
    """The record's ID as the admin names it in its own rows (a row labelled "ID" or "<Kind> ID": a public ID such
    as "pi_3Nx…"), or None."""
    label = str(_("ID")).casefold()

    def is_id(row: DetailRow) -> bool:
        words = str(row.label).casefold()
        return words == label or words.endswith(f" {label}")

    return next((row.value for row in rows if is_id(row) and row.value), None)


def public_id(model_admin: Any, obj: Any) -> Any:
    """The ID people see for the record: its admin's `ui_id_field`, else a `public_id` field ("po_t6fB…"), else
    the primary key."""
    name = getattr(model_admin, "ui_id_field", None) or "public_id"
    found = _model_field(obj, name)
    value = getattr(obj, found.attname, None) if found is not None and found.concrete else None
    return value or obj.pk


def record_id(model_admin: Any, request: HttpRequest, obj: Any) -> Any:
    """The ID the page header shows: the admin's own (own_id), else the record's public ID (public_id)."""
    found = own_id(list(model_admin.get_ui_details(request, obj)))
    return public_id(model_admin, obj) if found is None else found


def rail_rows(  # noqa: PLR0913 - what the rail leaves out
    model_admin: Any,
    request: HttpRequest,
    obj: Any,
    skip: set[str] | None = None,
    merged: list[Any] | None = None,
    taken: list[Any] | None = None,
) -> list[DetailRow]:
    """The summary rail's "Details": the ID (the admin's, else the public ID), the admin's own rows, the rows of an
    aside fieldset called "Details" (`merged`: one "Details", never two), timestamps, then related records (only what
    the page shows this person, and records they may view). What the page adds by itself isn't repeated: a label
    already there or in `taken` (the key facts strip's rows), related records the main column shows (`skip`: their
    field names). The admin's own rows stay as it gave them."""
    own = list(model_admin.get_ui_details(request, obj))
    shown = shown_fields(model_admin, request, obj)
    # An aside "Details" row with nothing in it (an active subscription's "Canceled") says nothing.
    added = [DetailRow(row.label, row.value) for row in merged or () if strip_tags(str(row.value)) != EMPTY]
    added += _timestamps(obj, shown)
    if own_id(own) is None:
        added.insert(0, DetailRow(_("ID"), str(public_id(model_admin, obj)), mono=True, copy=True))
    added = without_labels(added, [*own, *(taken or ())])
    rows = _unique([*own, *added])
    labels = {_key(row.label) for row in [*rows, *(taken or ())]}
    rows += _related(model_admin, request, obj, shown - (skip or set()), labels)
    return rows


def is_details(module: Any) -> bool:
    """A module whose title is "Details": the rail's own name, so its rows join the rail's "Details"."""
    return _key(module.title) == _key(_("Details"))


def module_fields(modules: list[Any]) -> set[str]:
    """The field names the modules show."""
    return {name for module in modules for name in flatten_fieldsets([(None, {"fields": module.fieldset.fields})])}


def without_labels(rows: list[DetailRow], others: list[Any]) -> list[DetailRow]:
    """`rows` without those whose label is among `others`' (the key facts strip's: ID, Created)."""
    taken = {_key(row.label) for row in others}
    return [row for row in rows if _key(row.label) not in taken]


def _key(label: Any) -> str:
    return str(label).casefold()


def _unique(rows: list[DetailRow]) -> list[DetailRow]:
    """Rows without a second of the same label (the first stays): an aside "ID" or "Created" the rail has already."""
    seen: set[str] = set()
    kept = []
    for row in rows:
        if _key(row.label) not in seen:
            seen.add(_key(row.label))
            kept.append(row)
    return kept


# --- Fieldsets as read-only modules -------------------------------------------------------------------------------


@dataclass
class Row:
    """One label / value row of a module."""

    label: Any
    value: Any
    help: Any = ""
    wide: bool = False


@dataclass
class Module:
    """One fieldset as a module of the record page: its rows, read-only, and the pencil that edits them."""

    key: str  # "fieldset-1": its element's id
    title: Any
    rows: list[Row] = field(default_factory=list)
    description: Any = ""
    edit: str = ""  # the pencil: this fieldset's form in a dialog (the whole form in the drawer when it has no name)
    edit_label: str = ""
    edit_container: str = "dialog"
    edit_rows: str = ""  # its form's skeleton while it loads (containers.js; ui/containers.py skeleton)
    aside: bool = False
    template: str = ""  # the admin's own template for its rows (ui_card_templates)
    after: str = ""  # more under its rows (ui_card_after)
    fieldset: Any = None


def _model_field(obj: Any, name: Any) -> Any:
    if not isinstance(name, str):
        return None
    try:
        return obj._meta.get_field(name)
    except FieldDoesNotExist:
        return None


def _copyable(value: Any) -> SafeString:
    return format_html(
        '<span class="el-copy-value">{}<button type="button" class="el-copy" data-copy="{}" data-copied="{}"'
        ' title="{}" aria-label="{}">{}</button></span>',
        value, value, _("Copied"), _("Copy"), _("Copy %(value)s") % {"value": value}, _copy_icon(),
    )  # fmt: skip


def _copy_icon() -> SafeString:
    from ..templatetags.ui import icon  # noqa: PLC0415

    return icon("clipboard", size=13)


def field_value(model_admin: Any, request: HttpRequest, obj: Any, admin_field: Any) -> Any:
    """A fieldset field's value as the record page shows it: a secret masked (`secret_fields`), dates with their time
    popover, related records as links (when this person may view them), emails with a copy button, choices by their
    label, "—" for none."""
    from ..templatetags.ui import ui_value  # noqa: PLC0415
    from ..widgets.secret import masked  # noqa: PLC0415

    if _name(admin_field) in (getattr(model_admin, "secret_fields", None) or ()):
        return masked(getattr(obj, _name(admin_field), None))
    found = _model_field(obj, _name(admin_field))
    raw = getattr(obj, found.attname, None) if found is not None and found.concrete else None
    if isinstance(found, models.DateTimeField):
        return time_html(raw) or EMPTY
    if isinstance(found, models.ForeignKey) and raw is not None and not _masked(admin_field):
        related = getattr(obj, found.name)
        href = related_link(model_admin, request, related)
        return format_html('<a class="el-link" href="{}">{}</a>', href, related) if href else str(related)
    if isinstance(found, models.EmailField) and raw:
        return _copyable(raw)
    if isinstance(found, models.ManyToManyField) and not _masked(admin_field):
        return _many(getattr(obj, found.name).all())
    if (shaped := _shaped(obj, found, raw)) is not None:
        return shaped
    value = admin_field.contents() if admin_field.is_readonly else ui_value(admin_field.field)
    return EMPTY if value is None or _blank(value) else value


EMPTY = "—"

# A value with no text of its own that still shows something: a picture, or a player (a video's <video>, a sound's
# <audio>), e.g. a read-only preview field.
PREVIEW_TAGS = ("<img", "<video", "<audio")


def _blank(value: Any) -> bool:
    """Nothing to show: no text (Django's "-" counts as none) and no picture or player."""
    shown = str(value)
    return strip_tags(shown).strip() in ("", "-") and not any(tag in shown for tag in PREVIEW_TAGS)
HEX_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")


def money_text(amount: Any, currency: str) -> str:
    """An amount in its currency as the project writes money (`SUPERAPP_MONEY_FORMAT`: a dotted path to a function
    of (amount, currency), e.g. "€13,672.76 EUR"), else "13,672.76 EUR"."""
    from django.conf import settings  # noqa: PLC0415
    from django.utils.module_loading import import_string  # noqa: PLC0415

    path = getattr(settings, "SUPERAPP_MONEY_FORMAT", "")
    if path:
        return str(import_string(path)(amount, currency))
    return f"{formats.number_format(amount, 2, force_grouping=True)} {currency}".strip()


def currency_of(obj: Any, found: Any) -> str:
    """The currency of a money field: a two-decimal DecimalField on a record with a `currency` field ("" otherwise)."""
    if not isinstance(found, models.DecimalField) or found.decimal_places != 2:  # noqa: PLR2004
        return ""
    if _model_field(obj, "currency") is None:
        return ""
    return str(getattr(obj, "currency", "") or "")


def _shaped(obj: Any, found: Any, raw: Any) -> Any:
    """A value whose kind says how to show it: money with its currency, a list as words, a colour with a swatch."""
    if raw is None or found is None:
        return None
    if currency := currency_of(obj, found):
        return money_text(raw, currency)
    if isinstance(found, models.JSONField) and isinstance(raw, list) and all(isinstance(i, str | int | float) for i in raw):
        return ", ".join(str(item) for item in raw) or EMPTY
    if isinstance(found, models.CharField) and isinstance(raw, str) and HEX_COLOUR.fullmatch(raw):
        return format_html('<span class="el-swatch" style="background:{}" aria-hidden="true"></span>{}', raw, raw.upper())
    return None


# A fieldset class: the fieldset is in the edit form, not a module of the page.
FORM_ONLY = "ui-form-only"
# Related records a many-to-many value names before "and 3 more".
MANY_SHOWN = 5


def _many(queryset: Any) -> Any:
    """A many-to-many value as words: "Editors, Writers and 3 more" (one query), "—" for none."""
    found = list(queryset[: MANY_SHOWN + 1])
    if not found:
        return EMPTY
    names = ", ".join(str(item) for item in found[:MANY_SHOWN])
    if len(found) <= MANY_SHOWN:
        return names
    more = queryset.count() - MANY_SHOWN
    return ngettext("%(names)s and %(count)d more", "%(names)s and %(count)d more", more) % {
        "names": names, "count": more,
    }  # fmt: skip


def _masked(admin_field: Any) -> bool:
    return not admin_field.is_readonly and admin_field.field.is_hidden


def _wide(admin_field: Any) -> bool:
    """A value that takes the module's whole width: `ui_wide`, or text written in lines (a textarea)."""
    from ..templatetags.ui import ui_wide  # noqa: PLC0415

    if ui_wide(admin_field):
        return True
    return not admin_field.is_readonly and "textarea" in type(admin_field.field.field.widget).__name__.lower()


def _name(admin_field: Any) -> Any:
    return admin_field.field["name"] if admin_field.is_readonly else admin_field.field.name


def _rows(model_admin: Any, request: HttpRequest, obj: Any, fieldset: Any, skip: set[str]) -> tuple[list[Row], bool]:
    """A fieldset's rows (a line of several fields is one row) and whether any of its fields can be edited."""
    rows, editable = [], False
    for line in fieldset:
        shown = [f for f in line if not _masked(f) and _name(f) not in skip]
        editable = editable or any(not f.is_readonly for f in line)
        if not shown:
            continue
        if len(shown) == 1:
            one = shown[0]
            label = one.field["label"] if one.is_readonly else one.field.label
            help_text = one.field.get("help_text", "") if one.is_readonly else one.field.help_text
            value = field_value(model_admin, request, obj, one)
            rows.append(Row(capfirst(str(label)), value, help=help_text, wide=_wide(one)))
            continue
        labels = " · ".join(capfirst(str(f.field["label"] if f.is_readonly else f.field.label)) for f in shown)
        values = [field_value(model_admin, request, obj, f) for f in shown]
        joined = format_html(" · ".join(["{}"] * len(values)), *values)
        rows.append(Row(labels, joined))
    return rows, editable


def fieldset_slug(name: Any) -> str:
    """A fieldset's name in a URL (`?_fieldset=billing-information`)."""
    return slugify(str(name or ""))


def fieldset_modules(  # noqa: PLR0913 - what the modules leave out
    model_admin: Any,
    request: HttpRequest,
    obj: Any,
    adminform: Any,
    skip: set[str] | None = None,
    elsewhere: set[str] | None = None,
) -> list[Module]:
    """Each fieldset as a read-only module; its pencil opens its own form for whoever may change the record. Fields
    in `skip` (the metadata field: its own module) aren't rows; a fieldset left without rows isn't a module, nor one
    with the class "ui-form-only" (in the edit form only: the page shows those values its own way). Fields the page
    shows elsewhere (`elsewhere`: the header's status badge) aren't rows either, unless they are all a fieldset has
    (its pencil edits them)."""
    from . import containers  # noqa: PLC0415

    can_change = model_admin.has_change_permission(request, obj)
    own_templates = {str(k): v for k, v in getattr(model_admin, "ui_card_templates", {}).items()}
    after = {str(k): v for k, v in getattr(model_admin, "ui_card_after", {}).items()}
    modules = []
    for index, fieldset in enumerate(adminform, start=1):
        if FORM_ONLY in (fieldset.classes or ""):
            continue
        rows, editable = _rows(model_admin, request, obj, fieldset, (skip or set()) | (elsewhere or set()))
        if not rows and elsewhere:
            rows, editable = _rows(model_admin, request, obj, fieldset, skip or set())
        name = fieldset.name
        title = capfirst(str(name)) if name else capfirst(str(model_admin.model._meta.verbose_name))
        template = own_templates.get(str(name), "")
        if not rows and not template:
            continue
        pencil = edit_url(model_admin, obj, fieldset_slug(name) or None) if editable and can_change else ""
        whole = not fieldset_slug(name)  # an unnamed fieldset's pencil edits the whole form
        edit_rows = ""  # its form's skeleton while it loads (containers.js)
        if pencil:
            edit_rows = containers.adminform_rows(adminform, None if whole else fieldset)
        modules.append(
            Module(
                key=f"fieldset-{index}",
                title=title,
                rows=rows,
                description=fieldset.description or "",
                edit=pencil,
                edit_label=_("Edit %(name)s") % {"name": str(title).lower()} if pencil else "",
                edit_container="drawer" if whole else "dialog",
                edit_rows=edit_rows,
                aside="ui-aside" in (fieldset.classes or ""),
                template=template,
                after=after.get(str(name), ""),
                fieldset=fieldset,
            )
        )
    return modules


# --- Inlines and related records as tables -------------------------------------------------------------------------


@dataclass
class TableRow:
    cells: list[Any]
    href: str = ""
    obj: Any = None  # its "…" menu ({% object_actions_menu %}) when its admin is on the site
    name: str = ""  # its first cell in words: "Move Rock FM", "Select Rock FM"
    menu_url: str = ""  # an ordered list's "…": filled when it opens (ui/list/row_menu_host.html)
    container: str = ""  # "drawer": its link opens its edit form there (ui_related's "open": "edit")


@dataclass
class TableModule:
    """A compact read-only table of related records: an inline, or a reverse relation (`ui_related`)."""

    key: str
    title: Any
    columns: list[Any] = field(default_factory=list)
    numeric: list[bool] = field(default_factory=list)
    rows: list[TableRow] = field(default_factory=list)
    count: int = 0
    more: str = ""  # "N results": the related list filtered to this record
    add: str = ""  # "+": add one with this record filled in
    add_label: str = ""
    add_container: str = "drawer"  # "page": a document editor (ui_editor), not a container
    add_rows: str = ""  # its add form's skeleton while it loads (containers.js; ui/containers.py skeleton)
    empty: Any = ""
    menus: bool = False
    # An ordered list (ui/related_lists.py): every row, in its order; where its order and removal go (POST), for
    # whoever may change / delete those records; what a row is called ("station", "stations").
    ordered: bool = False
    reorder: str = ""
    remove: str = ""
    thing: str = ""
    things: str = ""

    @property
    def heads(self) -> list[tuple[Any, bool]]:
        """(label, is a number) per column."""
        return list(zip(self.columns, self.numeric or [False] * len(self.columns), strict=False))

    @property
    def body(self) -> list[tuple[TableRow, list[tuple[Any, bool]]]]:
        """Each row with (value, is a number) per cell."""
        numeric = self.numeric or [False] * len(self.columns)
        return [(row, list(zip(row.cells, numeric, strict=False))) for row in self.rows]

    @property
    def more_label(self) -> str:
        return ngettext("%(count)d result", "%(count)d results", self.count) % {"count": self.count}


def _read_row(inline_form: Any) -> tuple[list[str], list[Any]]:
    """An inline form's labels and values as read mode shows them (ui_value: choices' labels, related names)."""
    from ..templatetags.ui import ui_value  # noqa: PLC0415

    instance = getattr(inline_form.form, "instance", None)
    labels, values = [], []
    for fieldset in inline_form:
        for line in fieldset:
            for admin_field in line:
                if admin_field.is_readonly:
                    labels.append(capfirst(str(admin_field.field["label"])))
                    values.append(_or_empty(admin_field.contents()))
                elif not admin_field.field.is_hidden:
                    labels.append(capfirst(str(admin_field.field.label)))
                    found = _model_field(instance, admin_field.field.name) if instance is not None else None
                    raw = getattr(instance, found.attname, None) if found is not None and found.concrete else None
                    if (shaped := _shaped(instance, found, raw)) is not None:
                        values.append(shaped)
                        continue
                    value = ui_value(admin_field.field)
                    values.append(time_html(value) if isinstance(value, dt.date) else _or_empty(value))
    return labels, values


def _filtered_list(model_admin: Any, model: Any, fk: Any, obj: Any) -> str:
    """The related model's own list filtered to this record (`?customer__id__exact=12`), when its admin is on the
    site."""
    site = model_admin.admin_site
    if model not in site._registry or fk is None:
        return ""
    url = _admin_url(site.name, model._meta, "changelist")
    target = getattr(fk, "target_field", None)
    lookup = f"{fk.name}__{target.name}__exact" if target is not None else fk.name
    return f"{url}?{lookup}={obj.pk}" if url else ""


def _add_with(model_admin: Any, request: HttpRequest, model: Any, fk: Any, obj: Any) -> str:
    """The related model's add form with this record filled in (`?customer=12`), for whoever may add one."""
    site = model_admin.admin_site
    related_admin = site._registry.get(model)
    if related_admin is None or fk is None or not related_admin.has_add_permission(request):
        return ""
    url = _admin_url(site.name, model._meta, "add")
    return f"{url}?{fk.name}={obj.pk}" if url else ""


def _row_link(model_admin: Any, request: HttpRequest, row: Any) -> tuple[str, bool]:
    """A related row's page (when its admin is on the site and lets this person view it), and whether it has an
    admin at all (its "…" menu)."""
    related_admin = model_admin.admin_site._registry.get(type(row))
    if related_admin is None:
        return "", False
    return related_link(model_admin, request, row), True


def _prefetch_shown(formset: Any, forms: list[Any]) -> None:
    """The records the shown rows name (their foreign keys), in one query per field rather than one per row."""
    model = formset.formset.model
    parent = getattr(formset.formset, "fk", None)
    names = [
        found.name for found in model._meta.concrete_fields
        if isinstance(found, models.ForeignKey) and found != parent and found.name in formset.formset.form.base_fields
    ]  # fmt: skip
    if names and forms:
        models.prefetch_related_objects([form.original for form in forms], *names)


def inline_modules(model_admin: Any, request: HttpRequest, obj: Any, inline_admin_formsets: Any) -> list[TableModule]:
    """Each inline as a compact table of its saved rows (the first five): Django's formset of the inline, whose rows
    come from the inline's own `get_queryset(request)`. An inline this person may not view isn't shown."""
    modules = []
    for index, formset in enumerate(inline_admin_formsets or (), start=1):
        if not formset.opts.has_view_permission(request, obj):
            continue
        saved = [form for form in formset if getattr(form, "original", None) is not None]
        _prefetch_shown(formset, saved[:INLINE_ROWS])
        columns: list[Any] = []
        rows = []
        menus = False
        for inline_form in saved[:INLINE_ROWS]:
            labels, values = _read_row(inline_form)
            columns = columns or labels
            href, has_admin = _row_link(model_admin, request, inline_form.original)
            menus = menus or has_admin
            rows.append(TableRow(values, href=href, obj=inline_form.original if has_admin else None))
        model = formset.formset.model
        fk = getattr(formset.formset, "fk", None)
        title = capfirst(str(formset.opts.verbose_name_plural))
        add = _add_with(model_admin, request, model, fk, obj)
        add_container = "drawer"
        if not add and formset.has_add_permission:
            add = edit_url(model_admin, obj)  # the record's whole form: the inline is part of it
        modules.append(
            TableModule(
                key=f"inline-{index}",
                title=title,
                columns=columns,
                numeric=[False] * len(columns),
                rows=rows,
                count=len(saved),
                more=_filtered_list(model_admin, model, fk, obj),
                add=add,
                add_label=_("Add %(name)s") % {"name": formset.opts.verbose_name},
                add_container=add_container,
                empty=_("No %(names)s") % {"names": formset.opts.verbose_name_plural},
                menus=menus,
            )
        )
    return modules


def _related_columns(related_admin: Any, request: HttpRequest, fk: Any, wanted: Any) -> list[Any]:
    names = list(wanted) if wanted else list(related_admin.get_list_display(request))
    names = [n for n in names if n not in ("action_checkbox", fk.name, "ui_look")]
    return names[: len(names) if wanted else RELATED_COLUMNS]


def _cell(related_admin: Any, name: Any, row: Any) -> tuple[Any, bool]:
    """A related row's cell as its list shows it (status badges, money, dates), and whether it is a number."""
    try:
        found, attr, value = lookup_field(name, row, related_admin)
    except (AttributeError, ObjectDoesNotExist):
        return EMPTY, False
    label = getattr(attr, "label", None)
    if label:
        return display_for_label(value, EMPTY, label), False
    if isinstance(value, dt.date):
        return time_html(value), False
    numeric = isinstance(value, int | float) and not isinstance(value, bool)
    if found is not None:
        if value is not None and (currency := currency_of(row, found)):
            return money_text(value, currency), True
        if isinstance(found, models.DecimalField | models.IntegerField | models.FloatField):
            numeric = True
        if shows_rich_text(related_admin, found):
            return _or_empty(plain_text(str(value), lines=True)), False
        return _or_empty(display_for_field(value, found, EMPTY)), numeric
    boolean = getattr(attr, "boolean", False)
    return _or_empty(display_for_value(value, EMPTY, boolean)), numeric


def _or_empty(shown: Any) -> Any:
    """"—" for a cell with nothing in it (Django's "-" and "" alike); a picture or a player alone is something."""
    return EMPTY if _blank(shown) else shown


def related_modules(model_admin: Any, request: HttpRequest, obj: Any) -> list[TableModule]:
    """The admin's `ui_related` as tables: each entry a reverse relation's accessor ("payments"), or (accessor,
    {"columns": [...], "title": ..., "add": False (no "+": records that never start from here), "rows": how many
    (TABLE_ROWS), "more": False (no "N results" link: a relation shown only here), "open": "edit" (a row opens its edit
    form in the drawer, for whoever may change it; else its page)}); with
    "order_field" and "remove" an ordered list whose rows move and go (ui/related_lists.py). The rows and their count
    come from the related admin's own queryset (`get_queryset(request)`: its scoping, soft deletes, per-person
    filters) filtered to this record, never from the relation's manager; a row its admin doesn't let this person view
    (object permissions) is left out. One with no admin on the site, or whose admin doesn't let this person view its
    records, isn't shown."""
    site = model_admin.admin_site
    modules = []
    for entry in related_lists.related_lists(model_admin):
        related_admin = site._registry.get(entry.model)
        if related_admin is None or not related_admin.has_view_permission(request):
            continue
        modules.append(_related_module(model_admin, related_admin, request, obj, entry))
    return modules


def _related_module(
    model_admin: Any, related_admin: Any, request: HttpRequest, obj: Any, entry: related_lists.RelatedList
) -> TableModule:
    model, fk, options = entry.model, entry.fk, entry.options
    names = _related_columns(related_admin, request, fk, options.get("columns"))
    queryset = related_lists.rows(related_admin, request, entry, obj)
    # A link row of an ordered list opens the record it links (the station), when this person may view it.
    far = entry.far if entry.order_field or entry.removable else None
    if far is not None:
        queryset = queryset.select_related(far.name)
    queryset = _joined(related_admin, model, names, queryset)
    if entry.order_field:
        found = list(queryset)  # every row: an ordered list is never cut
        count = len(found)
    else:
        # An admin may show more rows of one relation (a station's last 20 songs) than the compact default.
        limit = options.get("rows") or TABLE_ROWS
        found = list(queryset[:limit])
        count = len(found) if len(found) < limit else queryset.count()
    # The related admin's own scoping made the queryset; its object rules decide each row.
    found = [row for row in found if related_admin.has_view_permission(request, row)]
    rows, numeric = [], [False] * len(names)
    for row in found:
        cells = []
        for at, name in enumerate(names):
            value, is_number = _cell(related_admin, name, row)
            cells.append(value)
            numeric[at] = numeric[at] or is_number
        linked = getattr(row, far.name) if far is not None else None
        href = (related_link(model_admin, request, linked) if linked is not None else "") or related_link(
            model_admin, request, row)  # fmt: skip
        container = ""
        # A record edited only from here (a station's stream) opens its form, not a page of its own.
        if options.get("open") == "edit" and far is None and related_admin.has_change_permission(request, row):
            edited = edit_url(related_admin, row)
            href, container = (edited, "drawer") if edited else (href, "")
        name = _words(cells[0]) if cells else str(row)
        rows.append(TableRow(cells, href=href, obj=row, name=name, container=container))
    module = TableModule(
        key=entry.key,
        title=options.get("title") or capfirst(str(model._meta.verbose_name_plural)),
        columns=[capfirst(str(label_for_field(n, model, related_admin))) for n in names],
        numeric=numeric,
        rows=rows,
        count=count,
        # No "N results" for a relation whose own list the project leaves out (it redirects).
        more=_filtered_list(model_admin, model, fk, obj) if options.get("more", True) else "",
        add=_add_with(model_admin, request, model, fk, obj) if options.get("add", True) else "",
        add_label=_("Add %(name)s") % {"name": model._meta.verbose_name},
        add_container="page" if getattr(related_admin, "ui_editor", "") == "document" else "drawer",
        empty=_("No %(names)s") % {"names": model._meta.verbose_name_plural},
        menus=True,
        thing=entry.things(1),
        things=entry.things(2),
    )
    if module.add:
        module.add_rows = _add_rows(related_admin, request, entry.order_field, fk)
    if entry.order_field or entry.removable:
        _list_controls(module, model_admin, related_admin, request, obj, entry)
    return module


def _add_rows(related_admin: Any, request: HttpRequest, order_field: str | None, fk: Any) -> str:
    """The skeleton of the related admin's add form as it opens from this record: this record locked on top, and an
    ordered list's place not asked (the new row goes last)."""
    from .containers import form_rows  # noqa: PLC0415

    return form_rows(related_admin, request, without=[order_field] if order_field else [], locked=[fk.name])


def _list_controls(  # noqa: PLR0913 - the module and what it needs
    module: TableModule, model_admin: Any, related_admin: Any, request: HttpRequest, obj: Any,
    entry: related_lists.RelatedList,
) -> None:
    """An ordered list's (and a list with `remove`'s) controls, for whoever may use them: the handles and "Save order"
    (change permission), the boxes and "Remove" (delete permission), "Add <thing>" in a dialog under the rows (add
    permission); each row's "…" is filled when it opens, so hundreds of rows stay light."""
    from .record_actions import admin_url  # noqa: PLC0415

    from django.utils.http import urlencode  # noqa: PLC0415

    module.ordered = bool(entry.order_field)
    if module.ordered:
        module.more = ""
        module.empty = _("No %(things)s yet.") % {"things": module.things}
        module.add_label = _("Add %(thing)s") % {"thing": module.thing}
        module.add_container = "page" if module.add_container == "page" else "dialog"
        if module.add:  # a form that opens as a page (widgets with scripts) comes back here
            module.add += "&" + urlencode({"back": admin_url(model_admin, "change", obj.pk)})
        if len(module.rows) > 1 and related_admin.has_change_permission(request):
            module.reorder = admin_url(model_admin, "related_order", obj.pk, entry.accessor)
    if entry.removable and module.rows and related_admin.has_delete_permission(request):
        module.remove = admin_url(model_admin, "related_remove", obj.pk, entry.accessor)
    site_name = model_admin.admin_site.name
    for row in module.rows:
        row.menu_url = _admin_url(site_name, entry.model._meta, "row_menu", row.obj.pk)


def related_row_names(
    related_admin: Any, request: HttpRequest, entry: related_lists.RelatedList, chosen: list[Any]
) -> list[str]:
    """The chosen rows as the list names them: each one's first column, in words ("Rock FM")."""
    names = _related_columns(related_admin, request, entry.fk, entry.options.get("columns"))
    if not names:
        return [str(row) for row in chosen]
    return [_words(_cell(related_admin, names[0], row)[0]) or str(row) for row in chosen]


def _words(cell: Any) -> str:
    """A cell's text without its markup ("Rock FM")."""
    return " ".join(strip_tags(str(cell)).split())


def _joined(related_admin: Any, model: Any, names: list[Any], queryset: Any) -> Any:
    """The related records with what their columns read joined, as their list joins it (`list_select_related`;
    without it, every foreign key among the columns): no query per row."""
    wanted = getattr(related_admin, "list_select_related", False)
    if wanted is True:
        return queryset.select_related()
    if wanted:
        return queryset.select_related(*wanted)
    joined = [name for name in names if isinstance(_model_field_of(model, name), models.ForeignKey)]
    return queryset.select_related(*joined) if joined else queryset


def _model_field_of(model: Any, name: Any) -> Any:
    if not isinstance(name, str):
        return None
    try:
        return model._meta.get_field(name)
    except FieldDoesNotExist:
        return None


# --- Metadata -------------------------------------------------------------------------------------------------------


def metadata_field(model_admin: Any, request: HttpRequest, obj: Any) -> str:
    """The record's JSON field of keys and values, when the admin names it (`ui_metadata_field = "metadata"`) and
    the page shows it to this person (its fieldsets for the request); else ""."""
    name = getattr(model_admin, "ui_metadata_field", None)
    if not name or not isinstance(_model_field(obj, name), models.JSONField):
        return ""
    return name if name in shown_fields(model_admin, request, obj) else ""


def metadata_editable(model_admin: Any, request: HttpRequest, obj: Any, name: str) -> bool:
    """Whether this person may edit the metadata field: shown, not read-only for them, and the record theirs to
    change."""
    if not name or name in model_admin.get_readonly_fields(request, obj):
        return False
    return bool(model_admin.has_change_permission(request, obj))


def metadata_rows(obj: Any, name: str) -> list[DetailRow]:
    """Its pairs as label / value rows (keys in their order)."""
    value = getattr(obj, name, None)
    if not isinstance(value, dict):
        return []
    return [DetailRow(str(key), item if isinstance(item, str) else _json(item)) for key, item in value.items()]


def _json(value: Any) -> str:
    import json  # noqa: PLC0415

    return json.dumps(value, ensure_ascii=False)


@dataclass(frozen=True)
class Eyebrow:
    """The small line above a record's title: its kind ("PAYMENT") with an icon, a link to its list."""

    label: str
    icon: str
    href: str


def eyebrow(model_admin: Any, context: dict[str, Any]) -> Eyebrow:
    """The model's name with the icon of the sidebar item that opens its list (`ui_eyebrow_icon` wins; "file")."""
    from .record_actions import admin_url  # noqa: PLC0415

    href = admin_url(model_admin, "changelist")
    icon = getattr(model_admin, "ui_eyebrow_icon", None) or _sidebar_icon(context.get("sidebar_navigation"), href)
    return Eyebrow(str(model_admin.opts.verbose_name), icon or "file", href)


def _sidebar_icon(groups: Any, href: str) -> str:
    """The icon of the sidebar item linking to `href` (a nested item without one: its parent's)."""

    def walk(items: Any, inherited: str) -> str:
        for item in items or ():
            icon = item.get("icon") or inherited
            link = str(item.get("link_callback") or item.get("link") or "")
            if href and link.split("?")[0] == href:
                return icon
            if found := walk(item.get("items"), icon):
                return found
        return ""

    for group in groups or ():
        if found := walk(group.get("items"), group.get("icon") or ""):
            return found
    return ""


# --- One field in a dialog, sections of the rail, a breakdown -------------------------------------------------------


def field_editable(model_admin: Any, request: HttpRequest, obj: Any, name: str) -> bool:
    """Whether this person may change one field of the record in its own dialog: an editable field of the model that
    the admin's fieldsets show them, not read-only for them, on a record they may change."""
    found = _model_field(obj, name)
    if found is None or not getattr(found, "editable", False) or found.primary_key:
        return False
    if name not in shown_fields(model_admin, request, obj) or name in model_admin.get_readonly_fields(request, obj):
        return False
    return bool(model_admin.has_change_permission(request, obj))


def field_edit_url(model_admin: Any, request: HttpRequest, obj: Any, name: str) -> str:
    """The URL of that field's dialog ("Edit ✎" after its value in the rail), or "" when the person may not."""
    from .record_actions import admin_url  # noqa: PLC0415

    if not field_editable(model_admin, request, obj, name):
        return ""
    return admin_url(model_admin, "field", obj.pk, name)


@dataclass(frozen=True)
class DetailSection:
    """A section of the rail after "Details" (get_ui_detail_sections): "Customer" with its ID, name and email."""

    title: str
    rows: list[DetailRow]


@dataclass(frozen=True)
class BreakdownRow:
    """One line of a breakdown (an amount and what made it): label, value (formatted money), an info tooltip, the
    lines it expands to (a refunded amount's refunds), `total` for the bottom line (bold, a rule above)."""

    label: str
    value: str
    info: str = ""
    children: tuple[tuple[str, str], ...] = ()
    total: bool = False


def breakdown_card(title: str, rows: list[BreakdownRow], before: str = "") -> Any:
    """A "Payment breakdown" module (ui/record/breakdown.html) as a card of the main column (get_ui_cards)."""
    from django.template.loader import render_to_string  # noqa: PLC0415

    from .pages import DetailCard  # noqa: PLC0415

    return DetailCard(render_to_string("ui/record/breakdown.html", {"title": title, "rows": rows}), before=before)
