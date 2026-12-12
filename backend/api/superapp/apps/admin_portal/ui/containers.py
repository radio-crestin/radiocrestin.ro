"""Containers: the right drawer and the small dialog that add, edit, quick-create and confirm open in, over the page
(themes/dashboard/DESIGN_SYSTEM.md §9 "Drawer and dialog"; js/components/containers.js).

The contract, for every view:

- A link opens its URL in a container: `<a href="<url>" data-ui-drawer>` (673 px; `data-ui-size="sm|md|lg"`) or
  `data-ui-dialog` (496 px; `data-ui-size="sm"` for a 368 px confirmation). `opens(kind, size)` gives the attributes.
  Without JavaScript the link is a page.
- The request carries `X-UI-Container: drawer|dialog` (`container_of(request)`); the view answers the container's body:
  `ui/containers/frame.html` (header, body, sticky footer; a form inside posts back into the same container).
- A form's answer: the form again with its errors (status 422, `invalid(response)`), `saved()` (204 +
  `HX-Trigger: ui:saved`: the container closes, the page re-renders what changed, the focus goes back), `created()`
  (204 + `ui:created` with the new record's value and label: a picker selects it) or `go(url)` (`HX-Redirect`).
- A drawer is in the address (`?drawer=<path>`): deep links work and Back closes it.

On a SuperAppModelAdmin (UIContainersMixin, part of ThemeAdminMixin) the admin's own add and change views answer as
containers, so validation, permissions, `save_model` / `save_related`, the history (`log_addition` / `log_change`),
the audit trail and `ui_seen` (only what changed is written) work as on Django's pages:

- Add ("Add customer", primary "Add customer"; `?<fk>=<pk>` pre-fills that foreign key and locks it): after create
  the new record's page (`HX-Redirect`); a record added from its parent's page (a locked foreign key) just appears
  there (`saved()`); a quick-create from a picker (`?_quick=<typed>`, a dialog) selects the new record (`created()`).
- Edit (`<change url>?_edit=1`: "Edit customer", primary "Update customer"; `?_fieldset=<slug of the fieldset's
  title>`: that fieldset only, in a dialog, "Edit billing information" / "Update"): after the save `saved()`.
  Without a container the same URLs are the form as a page, which saves back to the record's page.
- The form (ui/forms/): label above the field, help between them, errors under it (`aria-invalid`,
  `aria-describedby`), "(required)" only where required and optional fields mix, `classes=("collapse",)` fieldsets
  as a "<Name> ▾" disclosure, read-only fields of a saved record as a locked strip on top; inlines as summary rows
  whose own form swaps in (Back / Next; `ui_summary_fields` on the inline), or an editable table
  (`ui_inline_table = True`). A form whose widgets bring scripts of their own opens as a page.
- Delete asks in a small dialog ("Delete customer Ava Patel?", what goes with it, red "Delete customer"), then the
  list. `ui_archive_field` ("active", "is_active" or "archived_at") adds Archive / Unarchive (`<pk>/archive/`, a
  dialog with the accent button, `ui_archive_text` says what archiving hides); such a record that others use can
  only be archived (`delete_blocked`).

Options (on the admin, UIContainersMixin): ui_add_container ("drawer", "dialog", "page"), ui_archive_field,
ui_archive_text, ui_native_dates. On an inline: `ui_summary_fields` (what a summary row shows: field names, a tuple
for values on one line, `(("amount", "currency"), "interval")`; default its first two fields) and
`ui_inline_table = True` (an editable table instead, for rows of a few short fields).
"""

from __future__ import annotations

import functools
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar

from django import forms
from django.contrib.admin.options import TO_FIELD_VAR
from django.contrib.admin.utils import NestedObjects, quote, unquote
from django.contrib.admin.views.main import ChangeList
from django.core.exceptions import FieldDoesNotExist, PermissionDenied
from django.db import models, router, transaction
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import NoReverseMatch, path, reverse
from django.utils import timezone
from django.utils.text import capfirst, slugify
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from superapp.apps.admin_portal.ui import policy

if TYPE_CHECKING:
    from django.http import HttpRequest
    from django.utils.functional import Promise

HEADER = "X-UI-Container"
DRAWER_VAR = "drawer"  # the open drawer in the page's address (containers.js): the page's state, not a lookup
KINDS = ("drawer", "dialog")
EDIT_VAR, FIELDSET_VAR, QUICK_VAR = "_edit", "_fieldset", "_quick"
# Our own query parameters: never initial data of an add form.
OWN_VARS = frozenset({EDIT_VAR, FIELDSET_VAR, QUICK_VAR, "drawer", "back"})
SIZES = ("sm", "md", "lg")
ARCHIVE_FIELDS = ("active", "is_active", "archived_at")


# ---------------------------------------------------------------------------------------------------- the contract
def container_of(request: HttpRequest) -> str:
    """The container a request asks to be answered for ("drawer", "dialog"), or "" for a page."""
    kind = request.headers.get(HEADER, "")
    return kind if kind in KINDS else ""


def opens(kind: str = "drawer", size: str = "") -> dict[str, str]:
    """A link's attributes that open its href in a container (the href stays a page for a new tab and no JS)."""
    if kind not in KINDS:
        raise ValueError(f"A container is one of {KINDS}, not {kind!r}.")
    attrs = {f"data-ui-{kind}": "", "data-no-prefetch": ""}
    if size in SIZES:
        attrs["data-ui-size"] = size
    return attrs


def _triggered(event: str, detail: dict[str, Any]) -> HttpResponse:
    return HttpResponse(status=204, headers={"HX-Trigger": json.dumps({event: detail})})


def saved(*refresh: str) -> HttpResponse:
    """The container closes and the page shows the change: the regions named by id (each a partial of the page),
    else its [data-ui-refresh] regions and those that listen for ui:saved themselves."""
    return _triggered("ui:saved", {"refresh": list(refresh)} if refresh else {})


def created(obj: Any, value: Any = None) -> HttpResponse:
    """The container closes; the picker that opened it selects the new record (`value`: its key, default pk)."""
    return _triggered("ui:created", {"value": str(obj.pk if value is None else value), "label": str(obj)})


def go(url: str) -> HttpResponse:
    """The browser goes to `url` (a path of this site the view made)."""
    return HttpResponse(status=204, headers={"HX-Redirect": url})


def invalid(response: HttpResponse) -> HttpResponse:
    """The form again, with its errors: 422 (containers.js swaps it in; htmx leaves 4xx out otherwise)."""
    response.status_code = 422
    return response


def section_slug(name: Any) -> str:
    """A fieldset's `?_fieldset=` value: its title as a slug ("Billing information" -> "billing-information")."""
    return slugify(str(name or ""))


def is_autocomplete(widget: Any) -> bool:
    """Django's autocomplete (select2), also inside the "add / change related" wrapper. radiocrestin.ro, for
    upstream (the user: "all pages like …/stationsnowplaying/<id>/change/ should edit in modals"): a container loads
    its scripts (`scripts_of`, containers.js) and starts it, so a form with one opens in its container too."""
    from django.contrib.admin.widgets import AutocompleteMixin, RelatedFieldWidgetWrapper  # noqa: PLC0415

    inner = widget.widget if isinstance(widget, RelatedFieldWidgetWrapper) else widget
    return isinstance(inner, AutocompleteMixin)


def scripts_of(form: Any) -> dict[str, list[str]]:
    """The scripts and stylesheets of a container's form, in order (its autocompletes': jQuery, select2, Django's
    autocomplete.js), for containers.js to load once; empty when it has none."""
    media = form.media
    js = [media.absolute_path(path) for path in getattr(media, "_js", [])]
    css = [media.absolute_path(path) for paths in getattr(media, "_css", {}).values() for path in paths]
    return {"js": js, "css": css} if js else {}


def lower_first(text: Any) -> str:
    """"Billing information" -> "billing information" in a sentence; "VAT number" stays."""
    words = str(text)
    return words[:1].lower() + words[1:] if words[:1].isupper() and not words[1:2].isupper() else words


# ---------------------------------------------------------------------------------------------------- the form
@dataclass
class Locked:
    """A value that can't change here: the locked strip on top of the form."""

    label: Any
    value: Any


@dataclass
class Section:
    """A fieldset of the form: a heading (none for an untitled first one), its lines of fields."""

    name: Any
    description: Any
    lines: list[list[Any]]
    collapse: bool = False
    open: bool = True


@dataclass
class InlineRow:
    """One inline form: its summary row and its own form."""

    form: Any  # the InlineAdminForm
    prefix: str
    title: str
    sub: str
    saved: bool
    errors: bool
    deleted: bool
    lines: list[list[Any]] = field(default_factory=list)
    hidden: list[Any] = field(default_factory=list)
    delete: Any = None  # its DELETE box (a saved row the person removes)


@dataclass
class Inline:
    """An inline as summary rows (or an editable table) inside the drawer."""

    formset: Any  # the InlineAdminFormSet
    title: Any
    name: Any
    rows: list[InlineRow]
    template: InlineRow | None
    table: bool
    summary: list[list[str]]
    own: bool = False  # drawn by the inline's own template (CSV copy and paste: the edit page only)
    columns: list[Any] = field(default_factory=list)
    min_num: int = 0
    max_num: int = 1000
    can_delete: bool = True
    can_add: bool = True
    errors: list[Any] = field(default_factory=list)
    mixed: bool = False  # its form says "(required)" (required and optional fields mix)
    menu: list[Any] = field(default_factory=list)  # each row's "…": Edit, Duplicate, Delete


def _visible(admin_field: Any) -> bool:
    return not admin_field.is_readonly and not admin_field.field.is_hidden


def _locked_value(bound: Any) -> Any:
    """A disabled (locked) field's value in words: the related record's name, a choice's label."""
    value = bound.value()
    formfield = bound.field
    if isinstance(formfield, forms.ModelChoiceField) and value not in (None, ""):
        try:
            return str(formfield.queryset.get(pk=value))
        except (formfield.queryset.model.DoesNotExist, ValueError, TypeError):
            return value
    choices = dict(getattr(formfield, "choices", None) or [])
    return choices.get(value, value)


def form_sections(adminform: Any, *, add: bool) -> tuple[list[Locked], list[Section], list[Any], bool]:
    """The admin form's parts as the container draws them: the locked strip (a saved record's read-only fields and
    locked fields), the sections, the hidden fields, and whether "(required)" is said (required and optional mix)."""
    locked: list[Locked] = []
    sections: list[Section] = []
    hidden: list[Any] = []
    required = set()
    form = adminform.form
    for fieldset in adminform:
        lines = []
        for line in fieldset:
            shown = []
            for admin_field in line:
                if admin_field.is_readonly:
                    if not add:
                        locked.append(Locked(capfirst(str(admin_field.field["label"])), admin_field.contents()))
                    continue
                bound = admin_field.field
                if bound.is_hidden:
                    hidden.append(bound)
                elif bound.field.disabled:
                    locked.append(Locked(capfirst(str(bound.label)), _locked_value(bound)))
                else:
                    shown.append(bound)
                    required.add(bool(bound.field.required))
            if shown:
                lines.append(shown)
        if not lines:
            continue
        classes = str(fieldset.classes or "")
        collapse = "collapse" in classes.split()
        has_errors = any(form[b.name].errors for line in lines for b in line)
        sections.append(Section(fieldset.name, fieldset.description, lines, collapse,
                                open=not collapse or has_errors))  # fmt: skip
    return locked, sections, hidden, len(required) > 1


def _shown(bound: Any) -> str:
    """A field's value in words for a summary row: a choice's label, the related record's name, the text."""
    value = bound.value()
    if value in (None, "", [], {}):
        return ""
    formfield = bound.field
    if isinstance(formfield.widget, forms.CheckboxInput):
        return str(capfirst(bound.label)) if value else ""
    if isinstance(formfield, forms.ModelChoiceField):
        instance = getattr(bound.form, "instance", None)
        related = getattr(instance, bound.name, None) if instance is not None and not bound.form.is_bound else None
        if related is not None:
            return str(related)
        return str(_locked_value(bound))
    choices = getattr(formfield, "choices", None)
    if choices:
        return str(dict((str(k), v) for k, v in choices).get(str(value), value))
    return str(value)


def _summary_names(inline: Any, form: Any) -> list[list[str]]:
    """The inline's summary as field names: its `ui_summary_fields` (a name, or a tuple shown together), else its
    first two fields."""
    wanted = getattr(inline, "ui_summary_fields", None)
    if not wanted:
        names = [name for name, f in form.fields.items() if not f.widget.is_hidden and name not in ("DELETE", "id")]
        wanted = names[:2]
    return [[part] if isinstance(part, str) else list(part) for part in wanted]


def inline_parts(inline_admin_formsets: Any) -> list[Inline]:
    """Each inline of the form as summary rows (or an editable table) with each form's fields."""
    found = []
    for formset in inline_admin_formsets or ():
        inline = formset.opts
        raw = formset.formset
        rows: list[InlineRow] = []
        template = None
        summary: list[list[str]] = []
        required: set[bool] = set()
        for inline_form in formset:
            form = inline_form.form
            summary = summary or _summary_names(inline, form)
            lines, hidden = [], []
            for fieldset in inline_form:
                for line in fieldset:
                    shown = [f.field for f in line if _visible(f)]
                    hidden += [f.field for f in line if not f.is_readonly and f.field.is_hidden]
                    if shown:
                        lines.append(shown)
                        required.update(bool(b.field.required) for b in shown)
            if inline_form.needs_explicit_pk_field():
                hidden.append(inline_form.pk_field().field)
            fk_field = inline_form.fk_field()
            if fk_field:
                hidden.append(fk_field.field)
            parts = [" ".join(filter(None, (_shown(form[n]) for n in names if n in form.fields))) for names in summary]
            deleting = bool(raw.can_delete and "DELETE" in form.fields and form["DELETE"].value())
            row = InlineRow(
                inline_form, form.prefix, parts[0] if parts else "", " · ".join(p for p in parts[1:] if p),
                saved=inline_form.original is not None, errors=bool(form.errors) and not deleting, deleted=deleting,
                lines=lines, hidden=hidden, delete=form["DELETE"] if "DELETE" in form.fields else None,
            )  # fmt: skip
            if form.prefix.endswith("__prefix__"):
                template = row
            else:
                rows.append(row)
        sample = template or (rows[0] if rows else None)
        columns = [capfirst(str(f.label)) for line in (sample.lines if sample else []) for f in line]
        found.append(Inline(
            formset, capfirst(str(inline.verbose_name_plural)), str(inline.verbose_name), rows, template,
            table=bool(getattr(inline, "ui_inline_table", False)), summary=summary, columns=columns,
            own=own_template(inline),
            min_num=raw.min_num, max_num=raw.max_num, can_delete=bool(raw.can_delete),
            can_add=bool(formset.has_add_permission) and template is not None,
            errors=list(raw.non_form_errors()), mixed=len(required) > 1, menu=_row_menu(formset),
        ))  # fmt: skip
    return found


def native_date_widget(widget: Any) -> Any:
    """The browser's own date / time fields in place of Django's calendar widgets (Unfold's included), whose scripts
    a container swapped in by htmx doesn't run; None for any other widget (a project's own stays)."""
    from django.contrib.admin import widgets as admin_widgets  # noqa: PLC0415

    from superapp.apps.admin_portal.components.inputs import DateInput, SplitDateTimeInput, TimeInput  # noqa: PLC0415

    attrs = {k: v for k, v in getattr(widget, "attrs", {}).items() if k in ("disabled", "readonly", "required")}
    if isinstance(widget, admin_widgets.AdminSplitDateTime):
        return SplitDateTimeInput(attrs)
    if isinstance(widget, admin_widgets.AdminDateWidget):
        return DateInput(attrs)
    if isinstance(widget, admin_widgets.AdminTimeWidget):
        return TimeInput(attrs)
    return None


def first_empty(form: Any) -> None:
    """Mark the form's first visible, editable field without a value for the container's focus (containers.js
    focuses `[data-autofocus]`): after a quick-create's pre-filled name, the cursor waits in the next field."""
    for bound in form.visible_fields():
        if bound.field.disabled or bound.value() not in (None, "", [], ()):
            continue
        bound.field.widget.attrs["data-autofocus"] = ""
        return


def no_popups(widget: Any) -> None:
    """In a container a relation's select has none of Django's popup windows (add / change / view / delete next to
    it): the picker's "+ Add “<typed>”" adds in a dialog, and the record's own page is a click away."""
    from django.contrib.admin.widgets import RelatedFieldWidgetWrapper  # noqa: PLC0415

    if isinstance(widget, RelatedFieldWidgetWrapper):
        widget.can_add_related = widget.can_change_related = False
        widget.can_delete_related = widget.can_view_related = False


def own_template(inline: Any) -> bool:
    """An inline that keeps its own template on the edit page: CSV copy and paste (its script loads with the page)."""
    return bool(getattr(inline, "display_copy_action", False) or getattr(inline, "display_paste_action", False))


def _row_menu(formset: Any) -> list[Any]:
    """A summary row's "…" (container_inlines.js acts on data-inline-act): Edit, Duplicate, Delete."""
    from superapp.apps.admin_portal.ui.pages import MenuItem  # noqa: PLC0415

    name = str(formset.opts.verbose_name)
    items = [MenuItem(capfirst(_("Edit %(name)s") % {"name": name}), icon="edit", attrs={"data-inline-act": "edit"})]
    if formset.has_add_permission:
        items.append(MenuItem(capfirst(_("Duplicate %(name)s") % {"name": name}), icon="copy",
                              attrs={"data-inline-act": "duplicate"}))  # fmt: skip
    items += [MenuItem(separator=True),
              MenuItem(capfirst(_("Delete %(name)s") % {"name": name}), icon="trash", danger=True,
                       attrs={"data-inline-act": "remove"})]  # fmt: skip
    return items


# ---------------------------------------------------------------------------------------------------- delete, archive
def deleted_words(model_count: dict[Any, int], own: Any) -> str:
    """What else a delete takes with it, in one sentence ("This also deletes 3 invoices and 1 subscription."), or
    "" when nothing else goes."""
    from django.apps import apps  # noqa: PLC0415
    from django.utils.text import get_text_list  # noqa: PLC0415

    singular = {str(m._meta.verbose_name_plural): str(m._meta.verbose_name) for m in apps.get_models()}
    parts = []
    for plural, count in model_count.items():
        left = count - 1 if str(plural) == str(own) else count
        if left > 0:
            name = singular.get(str(plural), str(plural)) if left == 1 else str(plural)
            # Through ngettext: some languages join a count and a name by the count ("20 de stații" in Romanian).
            parts.append(ngettext("%(count)s %(name)s", "%(count)s %(name)s", left) % {"count": left, "name": name})
    if not parts:
        return ""
    return _("This also deletes %(things)s.") % {"things": get_text_list(parts, _("and"))}


def delete_blocked(model_admin: Any, request: HttpRequest, obj: Any) -> str:
    """Why the record can't be deleted now ("" when it can): other records protect it, or, for an archivable admin
    (`ui_archive_field`), other records use it: then it can only be archived.

    One EXISTS per relation that could say so (`_keeping_paths`, `_in_use`), never the related rows themselves:
    Django's collector read them all, a station's whole history on each record page view. Django's delete view still
    collects everything when someone deletes."""
    using = router.db_for_write(obj._meta.model)
    kept = _kept(obj, using)
    if getattr(model_admin, "ui_archive_field", None) and (kept or _in_use(obj, using)):
        plural = capfirst(str(obj._meta.verbose_name_plural))
        return _("%(names)s that are in use can only be archived.") % {"names": plural}
    if kept:
        return _("Other records still use this %(name)s, so it can't be deleted.") % {"name": obj._meta.verbose_name}
    return ""


def _kept(obj: Any, using: str) -> bool:
    """Whether a related record stops deleting `obj`. A RESTRICT one doesn't when deleting `obj` deletes it too, by
    another path: only then are the rows collected, as Django does."""
    restricted = False
    for related, lookup, restrict in _keeping_paths(obj._meta.concrete_model):
        if related._base_manager.using(using).filter(**{lookup: obj}).exists():
            if not restrict:
                return True
            restricted = True
    if not restricted:
        return False
    collector = NestedObjects(using=using, origin=obj)
    collector.collect([obj])
    return bool(collector.protected)


def _in_use(obj: Any, using: str) -> bool:
    """Whether deleting `obj` would delete other records with it (its many-to-many links included)."""
    from django.db.models.deletion import get_candidate_relations_to_delete  # noqa: PLC0415

    model = obj._meta.concrete_model
    for relation in get_candidate_relations_to_delete(model._meta):
        related = relation.related_model._meta.concrete_model
        if related is model or relation.on_delete is not models.CASCADE:
            continue
        if related._base_manager.using(using).filter(**{relation.field.name: obj}).exists():
            return True
    return False


@functools.cache
def _keeping_paths(model: Any) -> tuple[tuple[Any, str, bool], ...]:
    """The relations that can stop deleting a record of `model`, its own or those of what it cascades to: (the
    related model, the lookup from it back to the record, whether it is RESTRICT). PROTECT, RESTRICT, DO_NOTHING with
    a database constraint (the database refuses) and any on_delete of a project's own; never CASCADE, SET_NULL,
    SET_DEFAULT or SET(...). Cached: the schema doesn't change while the process runs."""
    from django.db.models.deletion import get_candidate_relations_to_delete  # noqa: PLC0415

    found: list[tuple[Any, str, bool]] = []

    def walk(current: Any, suffix: str, seen: frozenset[Any]) -> None:
        for relation in get_candidate_relations_to_delete(current._meta):
            related = relation.related_model._meta.concrete_model
            lookup = relation.field.name + suffix
            if relation.on_delete is models.CASCADE:
                if related not in seen:
                    walk(related, f"__{lookup}", seen | {related})
            elif _keeps(relation):
                found.append((related, lookup, relation.on_delete is models.RESTRICT))

    walk(model, "", frozenset({model}))
    return tuple(found)


def _keeps(relation: Any) -> bool:
    on_delete = relation.on_delete
    if on_delete in (models.SET_NULL, models.SET_DEFAULT) or getattr(on_delete, "__name__", "") == "set_on_delete":
        return False
    if on_delete is models.DO_NOTHING:
        return bool(getattr(relation.field, "db_constraint", True))
    return True  # PROTECT, RESTRICT, or a project's own


def archive_field(model_admin: Any) -> str:
    """The admin's archive field, when it names one the model has ("" otherwise)."""
    name = getattr(model_admin, "ui_archive_field", None) or ""
    try:
        model_admin.model._meta.get_field(name)
    except Exception:  # noqa: BLE001 - FieldDoesNotExist, or no name
        return ""
    return name


def is_archived(obj: Any, name: str) -> bool:
    value = getattr(obj, name, None)
    return value is not None if name.endswith("_at") else not value


def set_archived(obj: Any, name: str, archived: bool) -> None:
    if name.endswith("_at"):
        setattr(obj, name, timezone.now() if archived else None)
    else:
        setattr(obj, name, not archived)


# ---------------------------------------------------------------------------------------------------- the admin
def _admin_url(model_admin: Any, name: str, *args: Any) -> str:
    opts = model_admin.model._meta
    site = getattr(model_admin.admin_site, "name", "admin")
    try:
        return reverse(f"{site}:{opts.app_label}_{opts.model_name}_{name}", args=args)
    except NoReverseMatch:
        return ""


class ContainerChangeListMixin:
    """A change list that ignores the open drawer's `?drawer=`: it is no lookup (Django would answer `?e=1`, and the
    drawer of a reloaded or shared link would never open) and it stays out of the list's own links (pages, sorting,
    filters), which open no drawer."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.params.pop(DRAWER_VAR, None)  # the search form's hidden fields
        self.filter_params.pop(DRAWER_VAR, None)  # get_query_string: pages, sorting, filters

    params: dict[str, Any]
    filter_params: dict[str, Any]

    def get_filters_params(self, params: Any = None) -> Any:
        found = super().get_filters_params(params)  # type: ignore[misc]
        found.pop(DRAWER_VAR, None)  # not a lookup (read while __init__ runs)
        return found


class ContainerChangeList(ContainerChangeListMixin, ChangeList):
    """Django's ChangeList, ignoring `?drawer=` (an admin without the theme's list)."""


class UIContainersMixin:
    """The admin's add, change, delete and archive views as containers (this module's docstring)."""

    # Where "Add <name>" opens: "drawer" (default), "dialog" (a form of a few fields) or "page".
    ui_add_container: ClassVar[str] = "drawer"
    # A field that archives the record instead of deleting it ("active", "is_active", "archived_at").
    ui_archive_field: ClassVar[str | None] = None
    # What archiving hides, in one sentence for the dialog ("Archived products can't be sold.").
    ui_archive_text: ClassVar[str | Promise | None] = None
    # Dates and times in the browser's own fields (Django's calendar widgets need a page): False keeps Django's.
    ui_native_dates: ClassVar[bool] = True

    model: Any
    opts: Any
    admin_site: Any

    # ------------------------------------------------------------------ what the request asks for
    @staticmethod
    def _ui_section(request: HttpRequest) -> str:
        return str(request.GET.get(FIELDSET_VAR, "") or "")

    def _ui_form_request(self, request: HttpRequest, add: bool) -> bool:
        """The theme's form answers: the add form (the theme's add, in its container or as a page) and the edit form
        (in a container, or as a page with `_edit` / `_fieldset`)."""
        if add:
            return bool(getattr(self, "ui_add_dialog", False))
        return bool(container_of(request)) or EDIT_VAR in request.GET or FIELDSET_VAR in request.GET

    def _ui_own_page(self, request: HttpRequest, add: bool) -> bool:
        """A container can't show this form: its widgets bring scripts, or the admin draws the form itself."""
        if add:
            return not getattr(self, "ui_add_dialog", False)
        return policy.own(self, "change_form_template")

    def get_urls(self) -> list[Any]:
        urls: list[Any] = super().get_urls()  # type: ignore[misc]
        if not archive_field(self):
            return urls
        opts = self.model._meta
        name = f"{opts.app_label}_{opts.model_name}_archive"
        view = self.admin_site.admin_view(self.archive_view)
        return [path("<path:object_id>/archive/", view, name=name), *urls]

    def get_fieldsets(self, request: HttpRequest, obj: Any = None) -> Any:
        """`?_fieldset=<slug>`: only that fieldset (its form saves only its fields)."""
        fieldsets = super().get_fieldsets(request, obj)  # type: ignore[misc]
        wanted = self._ui_section(request)
        if obj is None or not wanted:
            return fieldsets
        found = [fs for fs in fieldsets if fs[0] and section_slug(fs[0]) == wanted]
        if not found:
            raise Http404(_("This record has no such section."))
        return found[:1]

    def get_prepopulated_fields(self, request: HttpRequest, obj: Any = None) -> dict[str, Any]:
        """`?_fieldset=<slug>`: only what that fieldset's form holds, a field and the ones it fills from (Django's
        AdminForm fails on one the form doesn't have: a slug filled from a title, opened in another section)."""
        found: dict[str, Any] = super().get_prepopulated_fields(request, obj)  # type: ignore[misc]
        if obj is None or not self._ui_section(request):
            return found
        from django.contrib.admin.utils import flatten_fieldsets  # noqa: PLC0415

        shown = set(flatten_fieldsets(self.get_fieldsets(request, obj)))
        return {name: sources for name, sources in found.items() if name in shown and set(sources) <= shown}

    def get_inline_instances(self, request: HttpRequest, obj: Any = None) -> list[Any]:
        """A dialog (one fieldset, a quick-create) has no inlines."""
        if container_of(request) == "dialog" or self._ui_section(request):
            return []
        return super().get_inline_instances(request, obj)  # type: ignore[misc, no-any-return]

    def get_changeform_initial_data(self, request: HttpRequest) -> dict[str, Any]:
        """The add form starts from the URL's values (Django's) and, for a quick-create, from the typed text: first
        and last name when the form has both, else its first text field."""
        initial: dict[str, Any] = super().get_changeform_initial_data(request)  # type: ignore[misc]
        for name in OWN_VARS:
            initial.pop(name, None)
        typed = str(request.GET.get(QUICK_VAR, "") or "").strip()
        if typed:
            initial.update(self._ui_quick_initial(request, typed))
        return initial

    def _ui_quick_initial(self, request: HttpRequest, typed: str) -> dict[str, str]:
        from django.contrib.admin.utils import flatten_fieldsets  # noqa: PLC0415

        names = list(flatten_fieldsets(self.get_fieldsets(request)))
        if "first_name" in names and "last_name" in names:
            first, _space, last = typed.partition(" ")
            return {"first_name": first, "last_name": last.strip()}
        for name in names:
            try:
                model_field = self.model._meta.get_field(name)
            except Exception:  # noqa: BLE001 - FieldDoesNotExist: a form-only field
                continue
            if type(model_field).__name__ == "CharField" and not model_field.choices:
                return {name: typed}
        return {}

    def _ui_locked(self, request: HttpRequest) -> dict[str, str]:
        """The add URL's foreign keys (`?product=5`, from a parent's "+"): pre-filled and locked."""
        from django.core.exceptions import FieldDoesNotExist  # noqa: PLC0415

        found = {}
        for name, value in request.GET.items():
            if name in OWN_VARS or name.startswith("_") or not value:
                continue
            try:
                model_field = self.model._meta.get_field(name)
            except FieldDoesNotExist:
                continue
            if getattr(model_field, "many_to_one", False) and model_field.concrete:
                found[name] = value
        return found

    def get_preserved_filters(self, request: HttpRequest) -> str:
        """The list's filters a form takes back to it, without the drawer that list had open."""
        from django.http import QueryDict  # noqa: PLC0415
        from django.utils.http import urlencode  # noqa: PLC0415

        preserved: str = super().get_preserved_filters(request)  # type: ignore[misc]
        filters = QueryDict(preserved).get("_changelist_filters")
        if not filters or DRAWER_VAR not in QueryDict(filters):
            return preserved
        kept = QueryDict(filters, mutable=True)
        kept.pop(DRAWER_VAR)
        return urlencode({"_changelist_filters": kept.urlencode()}) if kept else ""

    def formfield_for_dbfield(self, db_field: Any, request: HttpRequest, **kwargs: Any) -> Any:
        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)  # type: ignore[misc]
        if formfield is not None and getattr(self, "ui_native_dates", True):
            native = native_date_widget(formfield.widget)
            if native is not None:
                formfield.widget = native
        if formfield is not None and container_of(request):
            no_popups(formfield.widget)
        return formfield

    def get_formsets_with_inlines(self, request: HttpRequest, obj: Any = None) -> Any:
        for formset, inline in super().get_formsets_with_inlines(request, obj):  # type: ignore[misc]
            if getattr(self, "ui_native_dates", True):
                for formfield in formset.form.base_fields.values():
                    native = native_date_widget(formfield.widget)
                    if native is not None:
                        formfield.widget = native
            yield formset, inline

    def get_form(self, request: HttpRequest, obj: Any = None, change: bool = False, **kwargs: Any) -> Any:
        form = super().get_form(request, obj, change=change, **kwargs)  # type: ignore[misc]
        if obj is None:
            for name, value in self._ui_locked(request).items():
                formfield = form.base_fields.get(name)
                if formfield is not None and formfield.queryset.filter(pk=value).exists():
                    formfield.disabled = True
                    formfield.initial = value
        return form

    # ------------------------------------------------------------------ add and change
    def _ui_add_kind(self) -> str:
        wanted = getattr(self, "ui_add_container", "drawer")
        return wanted if wanted in (*KINDS, "page") else "drawer"

    def ui_add_attrs(self) -> dict[str, str]:
        """The list's add button: opens the add form in its container (a page without JavaScript)."""
        if not getattr(self, "ui_add_dialog", True) or self._ui_add_kind() == "page":
            return {}
        return opens(self._ui_add_kind())

    def add_view(self, request: HttpRequest, form_url: str = "", extra_context: Any = None) -> HttpResponse:
        if container_of(request) and request.method == "GET":
            # Permission first: someone who may not add gets Django's 403, not a form built (or its FieldError) only
            # to choose the container.
            if self.has_add_permission(request) and self._ui_as_page(request, add=True):  # type: ignore[attr-defined]
                return go(request.get_full_path())  # the add page as a page
        return super().add_view(request, form_url, extra_context)  # type: ignore[misc, no-any-return]

    def change_view(
        self, request: HttpRequest, object_id: str, form_url: str = "", extra_context: Any = None
    ) -> HttpResponse:
        if container_of(request) and request.method == "GET":
            obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]
            # Permission first, as in add_view: without it, Django's own answer (403, or the record is gone).
            allowed = obj is not None and self.has_view_or_change_permission(request, obj)  # type: ignore[attr-defined]
            if allowed and self._ui_as_page(request, obj):
                from django.utils.http import urlencode  # noqa: PLC0415

                section = self._ui_section(request)
                query = urlencode({FIELDSET_VAR: section} if section else {EDIT_VAR: "1"})
                return go(f"{request.path}?{query}")
        return super().change_view(request, object_id, form_url, extra_context)  # type: ignore[misc, no-any-return]

    def _ui_as_page(self, request: HttpRequest, obj: Any = None, add: bool = False) -> bool:
        """A container can't show this form (the admin draws it, or its widgets bring scripts): it opens as a page."""
        return self._ui_own_page(request, add=add) or self._ui_scripts(request, obj)

    def _ui_scripts(self, request: HttpRequest, obj: Any = None) -> bool:
        """The form's widgets (or an inline's ordering) need scripts a swapped container doesn't run (`obj`: the
        record being changed, None to add). Django's autocompletes don't: the container loads theirs (scripts_of)."""
        own_form = getattr(self, "ui_add_form", None)
        if own_form is not None and obj is None:
            return bool(getattr(own_form(request=request).media, "_js", None))
        forms_ = [self.get_form(request, obj, change=obj is not None)]
        for formset, inline in self.get_formsets_with_inlines(request, obj):
            if getattr(inline, "ordering_field", None) or own_template(inline):
                return True
            forms_.append(formset.form)
        return any(getattr(f.widget.media, "_js", None) and not is_autocomplete(f.widget)
                   for form in forms_ for f in form.base_fields.values())

    def render_change_form(
        self, request: HttpRequest, context: dict[str, Any], add: bool = False, change: bool = False,
        form_url: str = "", obj: Any = None,
    ) -> HttpResponse:  # fmt: skip
        if not self._ui_form_request(request, add):
            return super().render_change_form(request, context, add, change, form_url, obj)  # type: ignore[misc, no-any-return]
        request._ui_container_form = True  # type: ignore[attr-defined]  # the record page's context isn't needed
        response: Any = super().render_change_form(request, context, add, change, form_url, obj)  # type: ignore[misc]
        kind = container_of(request)
        response.context_data["ui_c"] = self._ui_form_context(request, response.context_data, add, obj, kind)
        response.template_name = "ui/containers/admin_form.html" if kind else "ui/containers/admin_page.html"
        if request.method == "POST":
            invalid(response)
        return response

    def _ui_form_context(
        self, request: HttpRequest, context: dict[str, Any], add: bool, obj: Any, kind: str
    ) -> dict[str, Any]:
        from superapp.apps.admin_portal.ui import crumbs as breadcrumbs  # noqa: PLC0415

        adminform = context["adminform"]
        form = adminform.form
        if add and request.GET.get(QUICK_VAR) is not None and not form.is_bound:
            first_empty(form)  # the typed text filled one field: the cursor goes to the next to fill
        locked, sections, hidden, mixed = form_sections(adminform, add=add)
        inlines = inline_parts(context.get("inline_admin_formsets"))
        name = str(self.opts.verbose_name)
        section = self._ui_section(request)
        if add:
            title = getattr(self, "ui_add_label", None) or capfirst(_("Add %(name)s") % {"name": name})
            submit = title
        elif section:
            title = capfirst(_("Edit %(section)s") % {"section": lower_first(sections[0].name if sections else name)})
            submit = _("Save")  # radiocrestin.ro, for upstream: a section's dialog saves ("Save" / "Cancel"), as asked
            sections = [Section(None, s.description, s.lines) for s in sections]  # the title says it
        else:
            title = capfirst(_("Edit %(name)s") % {"name": name})
            submit = capfirst(_("Update %(name)s") % {"name": name})
        errors = list(form.non_field_errors())
        errors += [_("%(field)s: %(error)s") % {"field": capfirst(str(b.label)), "error": " ".join(b.errors)}
                   for b in hidden if b.errors]  # fmt: skip
        invalid_inlines = any(inline.errors or any(r.errors for r in inline.rows) for inline in inlines)
        # Only an inline row has errors: its own form opens (container_inlines.js).
        first_bad = next((r.prefix for i in inlines if not (i.table or i.own) for r in i.rows if r.errors), "")
        trail = breadcrumbs.within(self, request, obj) if obj is not None else breadcrumbs.trail(self, request)
        return {
            "kind": kind,
            "title": title,
            "summary": getattr(self, "ui_add_summary", None) if add else None,
            "submit": submit,
            "action": request.get_full_path(),
            "multipart": bool(context.get("has_file_field") or form.is_multipart()),
            "errors": errors,
            "invalid": bool(form.errors) or invalid_inlines,
            "locked": locked,
            "sections": sections,
            "hidden": hidden,
            "mixed": mixed,
            "inlines": inlines,
            "rows_inlines": any(not inline.table and not inline.own for inline in inlines),
            "open_row": first_bad if not form.errors else "",
            "crumbs": trail,
            "cancel": _admin_url(self, "change", quote(obj.pk)) if obj is not None else _admin_url(self, "changelist"),
            "scripts": json.dumps(scripts_of(form)) if kind else "",
        }

    def _ui_add_own_form(self, request: HttpRequest) -> HttpResponse:
        """An admin's own add form (`ui_add_form`, ui/admin.py) in its container: the same fields, preview and save;
        once saved, the new record's page (or `ui_add_done` in the container). Without one, the page as before."""
        kind = container_of(request)
        if not kind:
            return super()._ui_add_own_form(request)  # type: ignore[misc, no-any-return]
        from django.core.exceptions import ValidationError  # noqa: PLC0415
        from django.template.loader import render_to_string  # noqa: PLC0415

        from superapp.apps.admin_portal.ui.admin import ADD_PREVIEW_VAR  # noqa: PLC0415

        if not self.has_add_permission(request):  # type: ignore[attr-defined]
            raise PermissionDenied
        posted = request.method == "POST"
        form = self.ui_add_form(request.POST if posted else None, request.FILES if posted else None,  # type: ignore[attr-defined]
                                request=request)  # fmt: skip
        preview = getattr(self, "ui_add_preview", None)
        if posted and request.GET.get(ADD_PREVIEW_VAR) and preview:
            return HttpResponse(render_to_string(preview, {"form": form}, request=request))
        if posted and form.is_valid():
            try:
                obj = form.save()
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                done = getattr(self, "ui_add_done", None)
                if done:
                    context = {"obj": obj, "next": self.get_ui_add_next(request, obj),  # type: ignore[attr-defined]
                               "add_url": request.get_full_path(), "done": done, "kind": kind}  # fmt: skip
                    answer = TemplateResponse(request, "ui/containers/done.html", context)
                    answer["HX-Trigger"] = "ui-added"  # the list behind redraws
                    return answer
                return go(self.get_ui_add_next(request, obj))  # type: ignore[attr-defined]
        name = self.opts.verbose_name
        bound = [field for field in form if not field.is_hidden]
        context = {
            "title": getattr(self, "ui_add_label", None) or capfirst(_("Add %(name)s") % {"name": name}),
            "summary": getattr(self, "ui_add_summary", None),
            "form": form, "fields": bound, "hidden": [field for field in form if field.is_hidden],
            "mixed": len({bool(field.field.required) for field in bound}) > 1,
            "errors": form.non_field_errors(), "kind": kind, "preview": preview,
            "preview_url": f"{request.path}?{ADD_PREVIEW_VAR}=1",
            "multipart": form.is_multipart(),
        }  # fmt: skip
        response = TemplateResponse(request, "ui/containers/own_form.html", context)
        return invalid(response) if posted else response

    def render_delete_form(self, request: HttpRequest, context: dict[str, Any]) -> HttpResponse:
        obj = context.get("object")
        context["ui_impact"] = deleted_words(dict(context.get("model_count") or {}), self.opts.verbose_name_plural)
        # An archivable admin says "… can only be archived" for protected records too; others list what protects it.
        asks = obj is not None and not context.get("perms_lacking") and (archive_field(self) or not context.get("protected"))
        context["ui_blocked"] = delete_blocked(self, request, obj) if asks else ""
        context["ui_archive"] = _admin_url(self, "archive", quote(obj.pk)) if obj is not None and archive_field(self) else ""
        response: Any = super().render_delete_form(request, context)  # type: ignore[misc]
        if container_of(request):
            response.template_name = "ui/containers/delete.html"
        return response

    def delete_view(self, request: HttpRequest, object_id: str, extra_context: Any = None) -> HttpResponse:
        """A record others use (an archivable admin) can't be deleted: asked again by a POST, it is refused."""
        if request.method == "POST" and archive_field(self):
            obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]
            # Permission first: delete_blocked reads the record's relations only for someone who may delete it.
            may_delete = obj is not None and self.has_delete_permission(request, obj)  # type: ignore[attr-defined]
            if may_delete and delete_blocked(self, request, obj):
                raise PermissionDenied
        return super().delete_view(request, object_id, extra_context)  # type: ignore[misc, no-any-return]

    def response_add(self, request: HttpRequest, obj: Any, post_url_continue: Any = None) -> HttpResponse:
        kind = container_of(request)
        if not kind:
            return super().response_add(request, obj, post_url_continue)  # type: ignore[misc, no-any-return]
        if request.GET.get(QUICK_VAR) is not None and kind == "dialog":
            return created(obj, self._ui_picked_value(request, obj))
        if self._ui_locked(request):
            return saved()  # added from its parent's page: it appears there
        may_open = self.has_view_or_change_permission(request, obj)  # type: ignore[attr-defined]
        return go(_admin_url(self, "change", quote(obj.pk)) if may_open else _admin_url(self, "changelist"))

    def _ui_picked_value(self, request: HttpRequest, obj: Any) -> Any:
        """The new record's key for the picker that asked: the `_to_field` Django's own view checked (read the same
        way, checked again with to_field_allowed) when it names a concrete field, else the pk. Never any other
        attribute: the value goes back to the browser."""
        to_field = request.POST.get(TO_FIELD_VAR, request.GET.get(TO_FIELD_VAR))
        if not to_field or not self.to_field_allowed(request, to_field):  # type: ignore[attr-defined]
            return None
        try:
            model_field = self.model._meta.get_field(to_field)  # type: ignore[attr-defined]
        except FieldDoesNotExist:
            return None
        if not getattr(model_field, "concrete", False) or getattr(model_field, "many_to_many", False):
            return None
        return model_field.value_from_object(obj)

    def response_change(self, request: HttpRequest, obj: Any) -> HttpResponse:
        if container_of(request):
            # radiocrestin.ro, for upstream: a toast says it saved (the record page shows the change in place: its
            # #ui-detail loads itself again on ui:saved; detail_form.html).
            from django.contrib import messages  # noqa: PLC0415

            self.message_user(request, _("Changes saved"), messages.SUCCESS)  # type: ignore[attr-defined]
            return saved()
        if EDIT_VAR in request.GET or FIELDSET_VAR in request.GET:
            return HttpResponseRedirect(_admin_url(self, "change", quote(obj.pk)))
        return super().response_change(request, obj)  # type: ignore[misc, no-any-return]

    def response_delete(self, request: HttpRequest, obj_display: Any, obj_id: Any) -> HttpResponse:
        response: HttpResponse = super().response_delete(request, obj_display, obj_id)  # type: ignore[misc]
        if container_of(request) and response.status_code in {301, 302}:
            return go(response["Location"])
        return response

    # ------------------------------------------------------------------ archive
    def archive_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        """Archive (or unarchive) one record: a small dialog asking, then the record's page shows it."""
        name = archive_field(self)
        obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]
        if obj is None or not name:
            raise Http404
        if not self.has_change_permission(request, obj):  # type: ignore[attr-defined]
            raise PermissionDenied
        archived = is_archived(obj, name)
        verbose = str(self.opts.verbose_name)
        page = _admin_url(self, "change", quote(obj.pk))
        if request.method == "POST":
            with transaction.atomic(using=router.db_for_write(self.model)):
                set_archived(obj, name, not archived)
                obj.save(update_fields=[name])
                message = _("Unarchived.") if archived else _("Archived.")
                self.log_change(request, obj, message)  # type: ignore[attr-defined]
            return saved() if container_of(request) else HttpResponseRedirect(page)
        if archived:
            title = _("Unarchive %(kind)s %(name)s?") % {"kind": verbose, "name": obj}
            text = _("It can be used again, as before it was archived.")
            submit = capfirst(_("Unarchive %(kind)s") % {"kind": verbose})
        else:
            title = _("Archive %(kind)s %(name)s?") % {"kind": verbose, "name": obj}
            text = self.ui_archive_text or _(
                "It stays in your records, marked as no longer in use. You can unarchive it at any time."
            )
            submit = capfirst(_("Archive %(kind)s") % {"kind": verbose})
        context = {
            **self.admin_site.each_context(request),
            "opts": self.opts,
            "object": obj,
            "title": title,
            "ui_archive": {"title": title, "text": text, "submit": submit, "action": request.get_full_path(),
                           "back": page},  # fmt: skip
        }
        template = "ui/containers/archive.html" if container_of(request) else "ui/containers/archive_page.html"
        return TemplateResponse(request, template, context)
