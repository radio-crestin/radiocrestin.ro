"""Import and export on every SuperAppModelAdmin.

SuperAppModelAdmin is django-import-export's `ImportExportModelAdmin`: every admin imports and exports, with the
resource it names (`resource_classes = [CustomerResource]`; the showcase's are in
example/superapp/apps/showcase/resources.py) or django-import-export's resource of every model field. Either way the
resource is held to what each person may do in the admin (`held_to_access`, exchange_access.py): an export has the
list's rows and the fields the person sees, never an excluded field or a secret; an import sets, row by row, only what
the person's form for that row sets, on rows they may add or change.
radiocrestin.ro, for upstream: an admin imports only where it is set up (it names a resource, or says
`ui_import = True`; `ui_import = False` keeps a resource for export only), and no import or export reads a field whose
name is a credential or identifies a visitor (`export_secret_pattern`, EXPORT_SECRET_PATTERN; `export_exclude` names
more): exchange_access.hidden_fields.
`DataExchangeAdminMixin` makes it safe and plain-spoken on every admin, theme or not:

- **Formats** (exchange_formats.py): CSV, Excel (XLSX), JSON and YAML, bounded while they are read (rows, size, what
  an Excel file unpacks to, nesting, YAML aliases); a refused file says why. A project's own format settings win.
- **Storage** (upload_store.py): the file waits for Confirm in the database, not in one container's temp folder.
- **Permissions**: plain Django. An import needs the admin's add or change permission (and each row the one it
  uses: exchange_access.py), an export its view permission, each on top of django-import-export's own rule
  (`IMPORT_EXPORT_IMPORT_PERMISSION_CODE` / `IMPORT_EXPORT_EXPORT_PERMISSION_CODE`, when the project sets them:
  "import" then needs the model's `import_<model>` permission, which the project creates, as Django makes only add,
  change, delete and view).
  Without it the menu item is gone and the page answers 403. `get_import_refusal(request)` lets an admin refuse
  imports for a reason of its own (shown, and recorded as denied).
- **Which rows an import touches**: those of the admin's `get_queryset` for the person, by the resource's key (`id`,
  or its `import_id_fields`); a key of another row finds none (exchange_access.py).
- **Validation**: each imported row is checked by the model as the admin's form checks it (full_clean: field
  validators and the model's clean()); a row that fails is a problem of that row (`validating`). A resource whose Meta
  sets `clean_model_instances` itself keeps its choice.
- **Files**: an import never sets a FileField or ImageField, whatever the resource says; their columns are read-only
  and left out of the column list and the template (`without_file_columns`). The export keeps the names.
- **Preview**: every row checked; rows with a problem are listed and left out, the others can be imported
  (`import_partial = False`: all rows or none). Confirm saves all of them or none.
- **Audit trail**: every import and export, a refused file, a refused or denied import and a denied export
  ("data.import" / "data.export", with the model, format, file name and counts; never cell values).

With the theme's list the steps open as dialogs over it (`ui_exchange_dialogs`, ui/admin.py; ui/policy.py says when an
admin keeps django-import-export's pages instead); opened directly each step is a page. The import shows its columns
(`get_import_columns`) and offers a template file per format with every column and one example row (XLSX: a second
sheet describes the columns). The Export dialog's time zone, date range and columns: list_export.py.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

import tablib
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import FieldDoesNotExist, PermissionDenied, ValidationError
from django.db import models
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.urls import NoReverseMatch, path, reverse
from django.utils import timezone
from django.utils.text import capfirst, slugify
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from import_export.results import RowResult
from unfold.contrib.import_export.forms import ImportForm, SelectableFieldsExportForm

from superapp.apps.admin_portal.audit import Category, Result, record
from superapp.apps.admin_portal.ui import exchange_formats, list_export
from superapp.apps.admin_portal.ui.exchange_access import held_to_access
from superapp.apps.admin_portal.ui.exchange_formats import FileRefusedError, bounded, max_bytes, max_rows, megabytes
from superapp.apps.admin_portal.ui.upload_store import DatabaseStorage

if TYPE_CHECKING:
    from django.http import HttpRequest

AUDIT_IMPORT = "data.import"
# Field names no import or export holds (case aside): credentials, and what identifies a visitor or a session (an IP
# address: "ip", "ip_address", "last_ip", "visitor_ip", not "description"). radiocrestin.ro, for upstream.
EXPORT_SECRET_PATTERN = r"password|token|secret|api_key|key_hash|session_id|session_key|(^|_)ip(_|$)"
AUDIT_EXPORT = "data.export"
# The import template's formats: extension -> the name on its button.
TEMPLATE_FORMATS: dict[str, str] = {"csv": "CSV", "xlsx": "Excel", "json": "JSON", "yaml": "YAML"}
TEMPLATE_TYPES: dict[str, str] = {
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "json": "application/json",
    "yaml": "application/yaml",
}
# The request of the import being read: django-import-export's read-error hook gets only the form.
_REQUEST: ContextVar[HttpRequest | None] = ContextVar("admin_portal_import_request", default=None)


# -------------------------------------------------------------------------------------------------------------- forms
class FormatLabels:
    """The format list shows each format's `label` ("Excel (XLSX)"), not the library's lower-case title, and starts on
    the first (an import's file name picks its own, themes/base/js/components/exchange.js)."""

    def _init_formats(self, formats: list[Any]) -> None:
        super()._init_formats(formats)  # type: ignore[misc]
        labels = {str(i): str(getattr(f, "label", "") or f().get_title()) for i, f in enumerate(formats)}
        field = self.fields["format"]  # type: ignore[attr-defined]
        field.choices = [(value, labels.get(value, text)) for value, text in field.choices if value != ""]
        if field.choices:
            field.initial = field.choices[0][0]
        widget_choices = getattr(field.widget, "choices", None)
        if widget_choices is not None:
            field.widget.choices = field.choices


def _model_label(resource: Any, field_name: str) -> str:
    """A resource column's readable name: its own column name when it has one, else the model field's label."""
    field = resource.fields.get(field_name)
    if field is None:
        return field_name
    if field.column_name and field.column_name != field.attribute:
        return str(field.column_name)
    model = getattr(getattr(resource, "_meta", None), "model", None)
    model_field = _model_field(model, field.attribute or field_name)
    label = getattr(model_field, "verbose_name", None)
    return capfirst(str(label)) if label else field_name.replace("_", " ").capitalize()


class LabelledExportForm(FormatLabels, SelectableFieldsExportForm):  # type: ignore[misc]
    """Unfold's export form: each column ticked by its readable name."""

    def _get_field_label(self, resource: Any, field_name: str) -> str:
        return _model_label(resource(), field_name)


class LimitedImportForm(FormatLabels, ImportForm):  # type: ignore[misc]
    """Unfold's import form with the format names people read (the size limit is added to every import form,
    `DataExchangeAdminMixin.create_import_form`)."""


def check_size(upload: Any) -> None:
    """A file over `SUPERAPP_IMPORT_MAX_BYTES` is refused before it is stored or read."""
    limit = max_bytes()
    if upload is not None and getattr(upload, "size", 0) > limit:
        raise ValidationError(
            _("The file is too large: at most %(limit)s MB per import.") % {"limit": megabytes(limit)},
            code="too_large",
        )


# ------------------------------------------------------------------------------------------------------------ columns
@dataclass(frozen=True)
class ImportColumn:
    """One column of an import file, for the import's column list and the template file: its name in the file, its
    label, whether a row needs it, an example value and what to put in it."""

    name: str
    label: Any
    required: bool = False
    example: str = ""
    help: Any = ""


def _model_field(model: Any, attribute: str) -> Any:
    if model is None or not attribute:
        return None
    try:
        return model._meta.get_field(attribute.split("__")[0])
    except FieldDoesNotExist:
        return None


def _example_and_help(model_field: Any, id_field: bool) -> tuple[str, str]:  # noqa: C901, PLR0911, PLR0912
    """An example value and what goes in a column, from the model field's type."""
    if id_field:
        return "", _("Empty for a new row; the ID of an existing row updates that row.")
    if model_field is None:
        return "", ""
    own_help = str(model_field.help_text or "")
    if model_field.choices:
        values = [str(value) for value, _label in model_field.flatchoices][:8]
        words = _("One of: %(values)s.") % {"values": ", ".join(values)}
        return (values[0] if values else ""), (f"{own_help} {words}".strip())
    if model_field.many_to_many:
        related = model_field.related_model._meta.verbose_name_plural
        return "1,2", own_help or _("IDs of %(things)s, separated by commas.") % {"things": related}
    if model_field.is_relation:
        related = model_field.related_model._meta.verbose_name
        return "1", own_help or _("The ID of a %(thing)s.") % {"thing": related}
    hint = own_help
    if isinstance(model_field, models.BooleanField):
        return "true", hint or _("true or false.")
    if isinstance(model_field, models.DateTimeField):
        return "2026-01-31 14:30:00", hint or _("Date and time: YYYY-MM-DD HH:MM:SS.")
    if isinstance(model_field, models.DateField):
        return "2026-01-31", hint or _("Date: YYYY-MM-DD.")
    if isinstance(model_field, models.TimeField):
        return "14:30:00", hint or _("Time: HH:MM:SS.")
    if isinstance(model_field, models.DecimalField):
        return "19.99", hint or _("A number with a decimal point.")
    if isinstance(model_field, models.FloatField):
        return "1.5", hint or _("A number.")
    if isinstance(model_field, models.IntegerField):
        return "1", hint or _("A whole number.")
    if isinstance(model_field, models.EmailField):
        return "name@example.com", hint or _("An email address.")
    if isinstance(model_field, models.URLField):
        return "https://example.com", hint or _("A web address.")
    if isinstance(model_field, models.UUIDField):
        return "", hint or _("A UUID.")
    if isinstance(model_field, models.JSONField):
        return "{}", hint or _("JSON, as the export writes it.")
    if getattr(model_field, "max_length", None):
        return "", hint or _("Text, at most %(count)d characters.") % {"count": model_field.max_length}
    return "", hint or _("Text.")


def _is_file_field(model: Any, attribute: str | None) -> bool:
    """Whether a resource field's attribute (maybe across relations: "owner__photo") is a FileField or ImageField."""
    field = None
    for name in (attribute or "").split("__"):
        try:
            field = model._meta.get_field(name)
        except (AttributeError, FieldDoesNotExist):
            return False
        model = field.related_model
    return isinstance(field, models.FileField)


def validating(resource_class: Any) -> Any:
    """The import resource with the model's own validation on each row (`clean_model_instances`: full_clean, so field
    validators and the model's clean() run, as in the admin's form). django-import-export skips it by default. A
    resource whose Meta sets clean_model_instances itself keeps its choice."""
    if _sets_clean_model_instances(resource_class):
        return resource_class

    class Validating(resource_class):  # type: ignore[misc, valid-type]
        class Meta:
            clean_model_instances = True

    Validating.__name__ = Validating.__qualname__ = resource_class.__name__
    return Validating


def _sets_clean_model_instances(resource_class: Any) -> bool:
    metas = (vars(klass).get("Meta") for klass in resource_class.__mro__)
    return any(getattr(meta, "clean_model_instances", None) is not None for meta in metas if meta is not None)


def without_file_columns(resource_class: Any) -> Any:
    """The import resource with its FileField and ImageField columns read-only: the import, its column list and its
    template leave them out. django-import-export has no widget for files, so a cell would become the stored name
    as it is: a row could name another record's file, show its link (a signed one, on private storage), and make
    django-cleanup delete that file once the row changes again. The export keeps the names."""
    model = getattr(resource_class._meta, "model", None)

    class FileColumnsReadOnly(resource_class):  # type: ignore[misc, valid-type]
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            for field in self.fields.values():
                if _is_file_field(model, field.attribute):
                    field.readonly = True

    FileColumnsReadOnly.__name__ = FileColumnsReadOnly.__qualname__ = resource_class.__name__
    return FileColumnsReadOnly


def describe_columns(resource_class: Any) -> list[ImportColumn]:
    """The columns an import of `resource_class` reads, described from the model's fields."""
    resource = resource_class()
    model = getattr(resource._meta, "model", None)
    id_names = set(resource.get_import_id_fields())
    columns = []
    for field in resource.get_import_fields():
        if field.readonly:
            continue
        name = str(field.column_name)
        model_field = _model_field(model, field.attribute or "")
        is_id = (field.attribute in id_names or name in id_names) and (
            model_field is None or getattr(model_field, "primary_key", False)
        )
        example, hint = _example_and_help(model_field, is_id)
        required = bool(
            model_field is not None
            and not is_id
            and not model_field.blank
            and not model_field.null
            and not model_field.has_default()
            and not model_field.many_to_many
            and not isinstance(model_field, models.BooleanField)
        )
        label = getattr(model_field, "verbose_name", None) or name.replace("_", " ")
        columns.append(ImportColumn(name, capfirst(str(label)), required, example, hint))
    return columns


def template_file(columns: list[ImportColumn], fmt: str, title: str) -> tuple[Any, str]:
    """The import template in `fmt` (csv, xlsx, json, yaml): the header and one example row; XLSX gets a second
    sheet that says what goes in each column. Returns (body, content type)."""
    header = [column.name for column in columns]
    example = [column.example for column in columns]
    data = tablib.Dataset(example, headers=header, title=title[:31])
    if fmt == "xlsx":
        book = tablib.Databook([data])
        book.add_sheet(
            tablib.Dataset(
                *[
                    (c.name, str(c.label), _("yes") if c.required else _("no"), str(c.example), str(c.help))
                    for c in columns
                ],
                headers=[_("Column"), _("Name"), _("Required"), _("Example"), _("What goes in it")],
                title=str(_("Columns"))[:31],
            )
        )
        return book.export("xlsx"), TEMPLATE_TYPES[fmt]
    if fmt in {"json", "yaml"}:
        # A list of rows, as the import reads it (an empty example cell: no value).
        data = tablib.Dataset([value or None for value in example], headers=header)
    return data.export(fmt), TEMPLATE_TYPES[fmt]


# --------------------------------------------------------------------------------------------------------- audit
def record_exchange(admin: Any, request: Any, kind: str, *, result: str = Result.SUCCESS, **details: Any) -> None:
    """An import or export on the audit trail (`audit_admin = False` turns it off with the admin's other
    automatic entries)."""
    enabled = getattr(admin, "audit_admin_enabled", None)
    if callable(enabled) and not enabled():
        return
    opts = admin.model._meta
    record(
        AUDIT_IMPORT if kind == "import" else AUDIT_EXPORT,
        category=Category.CHANGE if kind == "import" else Category.EXPORT,
        request=request,
        object_type=opts.label_lower,
        object_label=str(capfirst(opts.verbose_name_plural)),
        result=result,
        details={"model": opts.label, **{key: value for key, value in details.items() if value not in (None, "")}},
    )


def _row_problem(row: Any) -> str:
    errors = [f"{name}: {' '.join(str(e) for e in errs)}" for name, errs in row.field_specific_errors.items()]
    errors += [str(e) for e in row.non_field_specific_errors]
    return _("Row %(row)d: %(problem)s") % {"row": row.number, "problem": " ".join(errors)}


def _first_problem(result: Any) -> str:
    if result.base_errors:
        return str(result.base_errors[0].error)
    for line, errors in result.row_errors():
        if errors:
            return _("Row %(row)d: %(problem)s") % {"row": line, "problem": errors[0].error}
    if result.invalid_rows:
        return _row_problem(result.invalid_rows[0])
    return ""


def _totals(result: Any) -> dict[str, int]:
    totals = result.totals
    return {
        "new": totals.get(RowResult.IMPORT_TYPE_NEW, 0),
        "updated": totals.get(RowResult.IMPORT_TYPE_UPDATE, 0),
        "deleted": totals.get(RowResult.IMPORT_TYPE_DELETE, 0),
        "skipped": totals.get(RowResult.IMPORT_TYPE_SKIP, 0),
        "invalid": totals.get(RowResult.IMPORT_TYPE_INVALID, 0),
    }


# ------------------------------------------------------------------------------------------------------------ admin
def _in_dialog(request: HttpRequest) -> bool:
    """Asked for from a container (X-UI-Container) or from Unfold's modal (htmx targeting #modal-content)."""
    from superapp.apps.admin_portal.ui.containers import container_of  # noqa: PLC0415

    htmx = getattr(request, "htmx", None)
    unfold_modal = bool(getattr(htmx, "request", False) and getattr(htmx, "target", None) == "modal-content")
    return unfold_modal or bool(container_of(request))


class DataExchangeAdminMixin:
    """Import and export on an admin (see the module's docstring). Mixed in before the ModelAdmin classes
    (SuperAppModelAdmin does)."""

    import_form_class = LimitedImportForm
    export_form_class = LabelledExportForm
    import_error_display = ("message",)
    # Rows with a problem are left out of the import and the others can be confirmed; False: all rows or none.
    import_partial: ClassVar[bool] = True
    # None: import where the admin names a resource; True: it gives one (get_import_resource_classes); False: none.
    ui_import: ClassVar[bool | None] = None
    # Fields no import or export holds, on top of the secrets and export_secret_pattern (exchange_access.hidden_fields).
    export_exclude: ClassVar[tuple[str, ...]] = ()
    export_secret_pattern: ClassVar[str | None] = EXPORT_SECRET_PATTERN

    model: Any
    opts: Any
    admin_site: Any

    # --- formats and storage -----------------------------------------------------------------------------------

    @property
    def import_formats(self) -> list[Any]:
        return exchange_formats.import_formats()

    @property
    def export_formats(self) -> list[Any]:
        return exchange_formats.export_formats()

    def get_import_formats(self) -> list[Any]:
        return [fmt for fmt in bounded(self.import_formats) if fmt.is_available() and fmt().can_import()]

    def get_export_formats(self) -> list[Any]:
        return [fmt for fmt in bounded(self.export_formats) if fmt.is_available() and fmt().can_export()]

    def get_tmp_storage_class(self) -> Any:
        """The database (upload_store.py), unless the admin or the project (`IMPORT_EXPORT_TMP_STORAGE_CLASS`) names
        another storage."""
        if getattr(self, "tmp_storage_class", None) is None and not getattr(
            settings, "IMPORT_EXPORT_TMP_STORAGE_CLASS", None
        ):
            return DatabaseStorage
        return super().get_tmp_storage_class()  # type: ignore[misc]

    def create_import_form(self, request: HttpRequest) -> Any:
        form = super().create_import_form(request)  # type: ignore[misc]
        field = form.fields.get("import_file")
        if field is not None:
            field.validators = [*field.validators, check_size]
        return form

    # --- permissions ---------------------------------------------------------------------------------------------

    def has_import_permission(self, request: HttpRequest, *args: Any, **kwargs: Any) -> bool:
        """Set up for this admin (import_set_up), django-import-export's rule and the admin's add or change permission:
        an import adds rows, changes them or both (each row is checked on its own: exchange_access.py)."""
        return bool(
            self.import_set_up()
            and super().has_import_permission(request)  # type: ignore[misc]
            and (self.has_add_permission(request) or self.has_change_permission(request))  # type: ignore[attr-defined]
        )

    def names_resource(self) -> bool:
        return bool(getattr(self, "resource_classes", None) or getattr(self, "resource_class", None))

    def import_set_up(self) -> bool:
        """Whether this admin takes imports at all (radiocrestin.ro, for upstream)."""
        return self.names_resource() if self.ui_import is None else bool(self.ui_import)

    def has_export_permission(self, request: HttpRequest, *args: Any, **kwargs: Any) -> bool:
        """django-import-export's rule and the admin's view permission."""
        return bool(
            super().has_export_permission(request)  # type: ignore[misc]
            and self.has_view_permission(request)  # type: ignore[attr-defined]
        )

    def get_import_refusal(self, request: HttpRequest) -> str | None:
        """Why this admin takes no import right now (shown to the person and recorded as denied), or None. Override
        for rules of the project's own (a read-only period, a table filled only by a sync, ...)."""
        return None

    def _allowed(self, request: HttpRequest, kind: str) -> None:
        allowed = self.has_import_permission(request) if kind == "import" else self.has_export_permission(request)
        if not allowed:
            set_up = kind != "import" or self.import_set_up()
            refused = _("No permission.") if set_up else _("This list takes no import.")
            record_exchange(self, request, kind, result=Result.DENIED, refused=refused)
            raise PermissionDenied

    def _refused(self, request: HttpRequest) -> HttpResponse | None:
        reason = self.get_import_refusal(request)
        if not reason:
            return None
        record_exchange(self, request, "import", result=Result.DENIED, refused=str(reason)[:300])
        messages.error(request, str(reason))
        return self._exchange_redirect(request, self._changelist_url())

    # --- import --------------------------------------------------------------------------------------------------

    def import_action(self, request: HttpRequest, **kwargs: Any) -> Any:
        self._allowed(request, "import")
        refused = self._refused(request)
        if refused is not None:
            return refused
        token = _REQUEST.set(request)
        try:
            response = super().import_action(request, **kwargs)  # type: ignore[misc]
        finally:
            _REQUEST.reset(token)
        self._after_preview(request, response)
        return self._ui_exchange(request, response, "import")

    def process_import(self, request: HttpRequest, **kwargs: Any) -> Any:
        self._allowed(request, "import")
        refused = self._refused(request) or self._upload_gone(request)
        if refused is not None:
            return refused
        return self._ui_exchange(request, super().process_import(request, **kwargs), "import")  # type: ignore[misc]

    def get_import_resource_classes(self, request: HttpRequest) -> list[Any]:
        """The admin's import resources held to the person's access (held_to_access), each row validated by the model
        (validating) and file columns read-only (without_file_columns)."""
        resources = super().get_import_resource_classes(request)  # type: ignore[misc]
        return [held_to_access(without_file_columns(validating(r)), self, request) for r in resources]

    def get_export_resource_classes(self, request: HttpRequest) -> list[Any]:
        """The admin's export resources held to the person's access (held_to_access): only the fields they see."""
        resources = super().get_export_resource_classes(request)  # type: ignore[misc]
        return [held_to_access(resource, self, request) for resource in resources]

    def get_import_data_kwargs(self, *args: Any, **kwargs: Any) -> Any:
        """All rows or none, also when Confirm finds a problem the preview didn't."""
        found: dict[str, Any] = dict(super().get_import_data_kwargs(*args, **kwargs))  # type: ignore[misc]
        found["rollback_on_validation_errors"] = True
        return found

    def add_data_read_fail_error_to_form(self, form: Any, e: Exception) -> None:
        """A file that can't be read: why, in plain words (on the audit trail too)."""
        if isinstance(e, FileRefusedError):
            reason = str(e)
        elif isinstance(e, UnicodeDecodeError):
            reason = _("The file isn't UTF-8 text. Save it as UTF-8 (in Excel: “CSV UTF-8”) and choose it again.")
        else:
            reason = _(
                "The file can't be read as the chosen format. Check the format, and that every row has the same "
                "columns as the first one (the column names)."
            )
        form.add_error("import_file", reason)
        request = _REQUEST.get()
        if request is not None:
            format_name, file_name = self._exchange_file(request)
            detail = (
                reason if isinstance(e, FileRefusedError | UnicodeDecodeError) else f"{reason} ({type(e).__name__})"
            )
            record_exchange(
                self, request, "import", result=Result.FAILED, refused=detail[:300], format=format_name, file=file_name
            )

    def _after_preview(self, request: HttpRequest, response: Any) -> None:
        """After the preview: the columns the import doesn't take named, rows with a problem left out
        (import_partial), a refused file on the trail, and the stored file removed when there is nothing to confirm."""
        context = getattr(response, "context_data", None)
        if not isinstance(context, dict):
            return
        result, form = context.get("result"), context.get("form")
        context["ui_ignored_columns"] = getattr(result, "ui_ignored_columns", [])
        if result is not None and form is not None and "confirm_form" not in context:
            if not result.has_errors() and self.import_partial and result.valid_rows():
                self._valid_rows_only(request, context, result, form)
            if "confirm_form" not in context:
                format_name, file_name = self._exchange_file(request)
                record_exchange(
                    self,
                    request,
                    "import",
                    result=Result.FAILED,
                    refused=_first_problem(result)[:300],
                    format=format_name,
                    file=file_name,
                    rows=len(result.rows),
                    preview=True,
                )
        if "confirm_form" not in context and form is not None and request.method == "POST":
            self._remove_upload(request)

    def _remove_upload(self, request: HttpRequest) -> None:
        """The file the library stored before reading it (the upload carries its name, also once the form took it out
        of cleaned_data with an error)."""
        name = getattr(request.FILES.get("import_file"), "tmp_storage_name", None)
        if not name:
            return
        try:
            self.get_tmp_storage_class()(name=name, **self.get_tmp_storage_class_kwargs()).remove()  # type: ignore[attr-defined]
        except OSError:
            pass  # a project's file storage that lost it already

    def _format(self, index: Any) -> Any:
        try:
            return self.get_import_formats()[int(index)]()
        except (IndexError, TypeError, ValueError):
            return None

    def _storage(self, name: str, file_format: Any) -> Any:
        return self.get_tmp_storage_class()(  # type: ignore[call-arg]
            name=name,
            encoding=None if file_format.is_binary() else self.from_encoding,  # type: ignore[attr-defined]
            read_mode=file_format.get_read_mode(),
            **self.get_tmp_storage_class_kwargs(),  # type: ignore[attr-defined]
        )

    def _valid_rows_only(self, request: HttpRequest, context: dict[str, Any], result: Any, form: Any) -> None:
        """A file where some rows have a problem: every problem is listed, and the rows without one can be imported.
        Confirm imports a copy of the file without the others (all of them or none, as always)."""
        if not result.has_validation_errors():
            return
        upload = form.cleaned_data["import_file"]
        file_format = self._format(form.cleaned_data["format"])
        name = getattr(upload, "tmp_storage_name", None)
        if file_format is None or not name:
            return
        stored = self._storage(name, file_format)
        data = stored.read()
        if data is None:
            return
        dataset = file_format.create_dataset(data)
        for number in sorted((row.number for row in result.invalid_rows), reverse=True):
            del dataset[number - 1]
        # tablib's own writer: the format's export would neutralise formulas, which an import must not change.
        kept = dataset.export(file_format.get_title())
        copy = self._storage("", file_format)
        copy.save(kept)
        upload.tmp_storage_name = copy.name
        stored.remove()  # only the copy waits for Confirm
        context["confirm_form"] = self.create_confirm_form(request, import_form=form)  # type: ignore[attr-defined]
        context["ui_left_out"] = result.invalid_rows

    def _upload_gone(self, request: HttpRequest) -> HttpResponse | None:
        """Confirm for a file that is no longer kept (expired, or confirmed already in another tab), or a Confirm that
        names none (a POST without the preview's fields): says so and goes back to choosing the file, never a server
        error."""
        form = self.create_confirm_form(request)  # type: ignore[attr-defined]
        if not form.is_valid():
            messages.error(request, _("There is no file to import: choose it again."))
            return self._exchange_redirect(request, self._admin_url("import"))
        file_format = self._format(form.cleaned_data["format"])
        if file_format is None or self._storage(form.cleaned_data["import_file_name"], file_format).read() is not None:
            return None
        messages.error(request, _("The file is no longer kept: choose it again."))
        return self._exchange_redirect(request, self._admin_url("import"))

    def process_result(self, result: Any, request: HttpRequest) -> HttpResponse:
        """After Confirm: what was imported on the trail; a problem found only now (the data changed since the
        preview) undoes everything and says so."""
        format_name, file_name = self._exchange_file(request)
        if result.has_errors() or result.has_validation_errors():
            problem = _first_problem(result)
            record_exchange(
                self, request, "import", result=Result.FAILED, refused=problem[:300], format=format_name, file=file_name
            )
            messages.error(
                request,
                _("Nothing was imported: %(problem)s Correct the file and import it again.") % {"problem": problem},
            )
            return HttpResponseRedirect(self._changelist_url())
        record_exchange(
            self, request, "import", format=format_name, file=file_name, rows=len(result.rows), **_totals(result)
        )
        response: HttpResponse = super().process_result(result, request)  # type: ignore[misc]
        return response

    def add_success_message(self, result: Any, request: HttpRequest) -> None:
        totals = _totals(result)
        text = _("Imported: %(new)d new, %(updated)d updated.") % totals
        if totals["deleted"]:
            text += " " + ngettext("%(count)d deleted.", "%(count)d deleted.", totals["deleted"]) % {
                "count": totals["deleted"]
            }
        if totals["skipped"]:
            text += " " + ngettext(
                "%(count)d row was unchanged.", "%(count)d rows were unchanged.", totals["skipped"]
            ) % {"count": totals["skipped"]}
        messages.success(request, text)

    def _exchange_file(self, request: HttpRequest) -> tuple[str, str]:
        """(the format's name, the file's name) of the import this request posts."""
        file_format = self._format(request.POST.get("format"))
        name = str(getattr(file_format, "label", "") or (file_format.get_title() if file_format else ""))
        upload = request.FILES.get("import_file")
        file_name = request.POST.get("original_file_name") or getattr(upload, "name", "") or ""
        return name, str(file_name)[:200]

    # --- import columns and template -----------------------------------------------------------------------------

    def get_import_columns(self, request: HttpRequest) -> list[ImportColumn]:
        """The columns the import reads, for its column list and the template file. Default: the import resource's
        columns, described from the model's fields; override for words of your own."""
        resources = self.get_import_resource_classes(request)  # type: ignore[attr-defined]
        return describe_columns(resources[0]) if resources else []

    def _template_formats(self) -> dict[str, str]:
        """The template files offered: those of TEMPLATE_FORMATS this admin imports."""
        offered = {format_class().get_extension() for format_class in self.get_import_formats()}
        return {fmt: label for fmt, label in TEMPLATE_FORMATS.items() if fmt in offered}

    def import_template_view(self, request: HttpRequest, fmt: str) -> HttpResponse:
        """A file with the import's columns and one example row."""
        if not self.has_import_permission(request):
            raise PermissionDenied
        if fmt not in self._template_formats():
            raise Http404
        columns = self.get_import_columns(request)
        body, content_type = template_file(columns, fmt, str(capfirst(self.opts.verbose_name_plural)))
        response = HttpResponse(body, content_type=content_type)
        name = slugify(str(self.opts.verbose_name_plural)) or self.opts.model_name
        response["Content-Disposition"] = f'attachment; filename="{name}-import-template.{fmt}"'
        return response

    def get_urls(self) -> Any:
        opts = self.model._meta
        custom = [
            path(
                "import-template/<str:fmt>/",
                self.admin_site.admin_view(self.import_template_view),
                name=f"{opts.app_label}_{opts.model_name}_import_template",
            )
        ]
        return custom + super().get_urls()  # type: ignore[misc]

    # --- export --------------------------------------------------------------------------------------------------

    def export_action(self, request: HttpRequest) -> Any:
        self._allowed(request, "export")
        return self._ui_exchange(request, super().export_action(request), "export")  # type: ignore[misc]

    def get_export_queryset(self, request: HttpRequest) -> Any:
        """The list's rows (its search, filters and view), within the export's date range (ui/list_export.py)."""
        queryset = super().get_export_queryset(request)  # type: ignore[misc]
        return list_export.within_range(self, request, queryset) if request.method == "POST" else queryset

    def get_valid_export_item_pks(self, request: HttpRequest) -> Any:
        """The rows an "export selected" POST (`export_items`) may name: the posted ones in this export's rows
        (`get_export_queryset`, the admin's scoping included). django-import-export's default is every row of the
        table, scanned once per posted value, and it took a row the person can't see. Each distinct value is cleaned
        by the key's column, its range validators included, so one the database can't hold is an invalid choice
        rather than an error."""
        key = self.model._meta.pk  # type: ignore[attr-defined]
        while key.is_relation:  # a one-to-one key: the column it points to (cleaning the relation queries)
            key = key.target_field
        posted = set()
        for value in set(request.POST.getlist("export_items")):
            try:
                posted.add(key.clean(value, None))
            except ValidationError:
                continue
        return self.get_export_queryset(request).filter(pk__in=posted).values_list("pk", flat=True)

    def get_data_for_export(self, request: HttpRequest, queryset: Any, **kwargs: Any) -> Any:
        """The library's table, its date-time columns in the export's time zone and named so ("created (UTC)")."""
        form = kwargs.get("export_form")
        resource_class = self.choose_export_resource_class(form, request)  # type: ignore[attr-defined]
        resource = resource_class(**self.get_export_resource_kwargs(request, **kwargs))  # type: ignore[attr-defined]
        fields = self.get_export_resource_fields_from_form(form)  # type: ignore[attr-defined]
        return list_export.export_in_zone(resource, queryset, fields, list_export.posted_zone(request), **kwargs)

    def get_export_data(self, file_format: Any, request: HttpRequest, queryset: Any, **kwargs: Any) -> Any:
        data = super().get_export_data(file_format, request, queryset, **kwargs)  # type: ignore[misc]
        self._record_export(request, file_format, queryset, kwargs.get("export_form"))
        return data

    def _do_file_export(self, file_format: Any, request: HttpRequest, queryset: Any, export_form: Any = None) -> Any:
        """CSV streams (rows written as they are read: list_export.csv_rows); the other formats are built whole."""
        from django.http import StreamingHttpResponse  # noqa: PLC0415
        from import_export.signals import post_export  # noqa: PLC0415

        resource_class = self.choose_export_resource_class(export_form, request)  # type: ignore[attr-defined]
        resource = resource_class(**self.get_export_resource_kwargs(request, export_form=export_form))  # type: ignore[attr-defined]
        if not list_export.streams(resource, file_format):
            return super()._do_file_export(file_format, request, queryset, export_form=export_form)  # type: ignore[misc]
        if not self.has_export_permission(request):
            raise PermissionDenied
        fields = self.get_export_resource_fields_from_form(export_form)  # type: ignore[attr-defined]
        rows = list_export.csv_rows(
            resource, queryset, fields, encoding=self.to_encoding or "utf-8",  # type: ignore[attr-defined]
            zone=list_export.posted_zone(request), export_form=export_form,
        )  # fmt: skip
        response = StreamingHttpResponse(rows, content_type=file_format.get_content_type())
        response["Content-Disposition"] = f'attachment; filename="{self.get_export_filename(request, queryset, file_format)}"'
        self._record_export(request, file_format, queryset, export_form)
        post_export.send(sender=None, model=self.model)  # type: ignore[attr-defined]
        return response

    def _record_export(self, request: HttpRequest, file_format: Any, queryset: Any, form: Any) -> None:
        fields = self.get_export_resource_fields_from_form(form) if form is not None else None  # type: ignore[attr-defined]
        record_exchange(
            self,
            request,
            "export",
            format=str(getattr(file_format, "label", "") or file_format.get_title()),
            rows=queryset.count(),
            fields=list(fields or []),
            filters={key: value for key, value in request.GET.items() if key not in {"p", "look"}},
            range=str(request.POST.get(list_export.RANGE_FIELD) or "all"),
            time_zone=list_export.zone_name(list_export.posted_zone(request)),
        )

    def get_export_filename(self, request: HttpRequest, queryset: Any, file_format: Any) -> str:
        """Named after the list and the day: "orders-2026-10-19.csv"."""
        name = slugify(str(self.opts.verbose_name_plural)) or self.opts.model_name
        return f"{name}-{timezone.localdate().isoformat()}.{file_format.get_extension()}"

    def _visible_first(self, request: HttpRequest, form: Any) -> int:
        """The export starts with the list's visible columns ticked (a column matches a field by its name or the field
        it sorts by; no match at all: every field stays ticked). Returns how many are not ticked."""
        if form is None or form.is_bound:
            return 0
        shown: set[str] = set()
        for column in self.get_list_display(request):  # type: ignore[attr-defined]
            name = str(column)
            shown.add(name)
            order = getattr(getattr(self, name, None), "admin_order_field", "") or ""
            shown.add(str(order).split("__")[0])
        boxes = {name: field for name, field in form.fields.items() if getattr(field, "is_selectable_field", False)}
        picked = {
            name for name, field in boxes.items() if name.removeprefix(f"{field.resource_name.lower()}_") in shown
        }
        if not picked or len(picked) == len(boxes):
            return 0
        for name, field in boxes.items():
            field.initial = name in picked
        return len(boxes) - len(picked)

    # --- pages and dialogs ---------------------------------------------------------------------------------------

    def _admin_url(self, name: str, *args: Any) -> str:
        opts = self.model._meta
        try:
            return reverse(f"{self.admin_site.name}:{opts.app_label}_{opts.model_name}_{name}", args=args)
        except NoReverseMatch:
            return ""

    def _changelist_url(self) -> str:
        return self._admin_url("changelist")

    def _exchange_redirect(self, request: HttpRequest, url: str) -> HttpResponse:
        """A redirect; asked for from a dialog or a container, the page loads fully (its message shows there)."""
        if _in_dialog(request):
            return HttpResponse(headers={"HX-Redirect": url})
        return HttpResponseRedirect(url)

    def _ui_exchange(self, request: HttpRequest, response: Any, kind: str) -> Any:
        """The theme's dialog and page: its header and words (only for the theme's own templates)."""
        from django.template.response import TemplateResponse  # noqa: PLC0415

        from superapp.apps.admin_portal.ui.containers import container_of  # noqa: PLC0415
        from superapp.apps.admin_portal.ui import crumbs  # noqa: PLC0415
        from superapp.apps.admin_portal.ui.pages import PageHeader  # noqa: PLC0415

        container = container_of(request)
        dialog = _in_dialog(request)
        if dialog and isinstance(response, HttpResponseRedirect):
            return HttpResponse(headers={"HX-Redirect": response["Location"]})
        if not getattr(self, "ui_exchange_dialogs", False):
            return response
        if not isinstance(response, TemplateResponse) or not isinstance(response.context_data, dict):
            return response
        things = self.opts.verbose_name_plural
        title = _("Import %(things)s") if kind == "import" else _("Export %(things)s")
        changelist = self._changelist_url()
        exchange: dict[str, Any] = {
            "dialog": dialog,
            "list_url": changelist,
            "things": things,
            "import_url": self._admin_url("import"),
            "confirm_url": self._admin_url("process_import"),
            "max_rows": max_rows(),
            "max_mb": megabytes(max_bytes()),
        }
        context = response.context_data
        if kind == "import":
            exchange["columns"] = self.get_import_columns(request)
            exchange["templates"] = [
                (label, self._admin_url("import_template", fmt)) for fmt, label in self._template_formats().items()
            ]
            exchange["accept"] = ",".join(
                sorted({f".{fmt().get_extension()}" for fmt in self.get_import_formats()} | {".yml"})
            )
            result, form = context.get("result"), context.get("form")
            exchange["invalid"] = "confirm_form" not in context and bool(
                (form is not None and form.is_bound and form.errors)
                or (result is not None and (result.has_errors() or result.has_validation_errors()))
            )
            if container:
                response.template_name = "ui/admin/import_container.html"
                if exchange["invalid"]:
                    response.status_code = 422  # containers.invalid: the form again, with its problems
        else:
            count = self.get_export_queryset(request).count()  # type: ignore[attr-defined]
            filtered = any(key not in {"p", "per", "o", "look"} for key in request.GET)
            if not count:
                scope = _("This view has no rows: nothing to export.")
            elif filtered:
                scope = ngettext(
                    "Exports the %(count)d row of this view, with its search and filters.",
                    "Exports the %(count)d rows of this view, with its search and filters.",
                    count,
                ) % {"count": count}
            else:
                scope = ngettext("Exports the %(count)d row.", "Exports all %(count)d rows.", count) % {"count": count}
            form = context.get("form")
            hidden = self._visible_first(request, form)
            boxes = [b for b in (form or ()) if getattr(b.field, "is_selectable_field", False)]
            date_name = list_export.date_field(self, request)
            exchange.update(
                count=count,
                scope=scope,
                more_fields=hidden,
                all_count=len(boxes),
                default_count=sum(1 for b in boxes if b.field.initial is not False),
                groups=list_export.column_groups(self, request, form) if form is not None else [],
                ranges=list_export.range_choices(request) if date_name else [],
                zones=list_export.zone_choices(request),
                columns_default=", ".join(str(b.label) for b in boxes if b.field.initial is not False),
                columns_all=", ".join(str(b.label) for b in boxes),
                date_label=capfirst(self.model._meta.get_field(date_name).verbose_name) if date_name else "",
                picker=list_export.custom_picker(request) if date_name else None,
                custom=request.POST.get(list_export.RANGE_FIELD) == "custom",
            )
            if container and request.method == "GET":
                response.template_name = "ui/admin/export_container.html"
        context.update(
            ui_page=PageHeader(title=capfirst(title % {"things": things}), crumbs=crumbs.trail(self, request)),
            ui_exchange=exchange,
        )
        return response
