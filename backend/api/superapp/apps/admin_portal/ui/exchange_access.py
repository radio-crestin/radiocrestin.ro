"""Import and export held to what each person may do in the admin (ui/data_exchange.py).

Every SuperAppModelAdmin imports and exports, with the resource it names or django-import-export's resource of every
model field. Either way `held_to_access` holds the resource to this person's access in this admin:

- **Export**: the list's rows (`get_export_queryset`: the admin's `get_queryset`, its search, filters and view), and
  only the fields this person sees there (`seen_fields`): the record page's fields (its fieldsets, read-only ones
  included), the read-only fields and the list's columns, and the primary key. Never a hidden field
  (`hidden_fields`: excluded, a secret, a password). A column of a named resource that is no model field (a method, a
  value of a related record) is that resource's own call.
- **Import**, checked row by row:
  - an existing row is one of `get_queryset(request)` and needs `has_change_permission(request, obj)`; a new row needs
    `has_add_permission`; a row the resource deletes needs `has_delete_permission(request, obj)`. A key the person may
    not change finds no row, and a new row can't set its key, so another person's row is never reached;
  - a row sets only the fields the person's form lets them set for it: the add form for a new row, the change form
    for that record, made for that record (so its read-only fields, and the fields its `__init__` disables or
    removes for that record, hold, e.g. a paid invoice's). Each value is cleaned by that form's field and the form,
    then the model validates the row (`validating`, data_exchange.py);
  - a column the person sees but may not set on that row (a read-only field, the key of a new row) is refused when its
    value differs from the row's. The same value passes, so an export imports back;
  - a column the import doesn't take (a field the person doesn't see, a hidden one, a read-only column of the
    resource) is ignored, and the preview names it (`ui_ignored_columns`).

`hidden_fields` fails closed: whatever names a field a secret hides it, for every resource, named or not.
  A row that breaks one of these is a problem of that row, named in the preview, and is never written.
"""

from __future__ import annotations

from collections import OrderedDict
from functools import cached_property
from typing import TYPE_CHECKING, Any

from django.core.exceptions import FieldDoesNotExist, FieldError, ObjectDoesNotExist, ValidationError
from django.forms import ModelChoiceField
from django.utils.translation import gettext as _

if TYPE_CHECKING:
    from django.http import HttpRequest


def held_to_access(resource_class: Any, model_admin: Any, request: HttpRequest) -> Any:
    """`resource_class` held to what this person may do in `model_admin` (the module's rules), for this request."""

    class HeldToAccess(AccessMixin, resource_class):  # type: ignore[misc, valid-type]
        portal_admin = model_admin
        portal_request = request

    HeldToAccess.__name__ = HeldToAccess.__qualname__ = resource_class.__name__
    # The resource's options as they are: django-import-export reads Meta one class up only, which a chain of
    # wrappers (validating, without_file_columns) outgrows.
    HeldToAccess._meta = resource_class._meta
    return HeldToAccess


def seen_fields(model_admin: Any, request: HttpRequest) -> set[str]:
    """The model fields this person sees in the admin: the record page's (its fieldsets), the read-only ones and the
    list's columns, and the primary key; never an excluded field or a secret."""
    from superapp.apps.admin_portal.ui.record import shown_fields  # noqa: PLC0415

    seen = shown_fields(model_admin, request, None)
    seen |= set(model_admin.get_readonly_fields(request)) | set(model_admin.get_list_display(request))
    return (seen | {model_admin.opts.pk.name}) - hidden_fields(model_admin, request)


def hidden_fields(model_admin: Any, request: HttpRequest) -> set[str]:
    """The fields no import or export reads or writes, whoever asks: the admin's excluded fields, the secrets the admin
    or the model names (`secret_fields`), a user's password, and any field the admin's forms show as a password or a
    secret."""
    from django.contrib.auth.base_user import AbstractBaseUser  # noqa: PLC0415

    model = model_admin.model
    hidden = set(model_admin.get_exclude(request) or ())
    hidden |= set(getattr(model_admin, "secret_fields", None) or ()) | set(getattr(model, "secret_fields", None) or ())
    if issubclass(model, AbstractBaseUser):
        hidden.add("password")
    return hidden | _named_secrets(model_admin) | _secret_form_fields(model_admin, request)


def _named_secrets(model_admin: Any) -> set[str]:
    """radiocrestin.ro, for upstream: the admin's `export_exclude`, and the fields whose name is a credential or
    identifies a visitor (`export_secret_pattern`, data_exchange.EXPORT_SECRET_PATTERN; None: no pattern)."""
    import re  # noqa: PLC0415

    hidden = set(getattr(model_admin, "export_exclude", None) or ())
    pattern = getattr(model_admin, "export_secret_pattern", None)
    if pattern:
        secret = re.compile(pattern, re.IGNORECASE)
        hidden |= {f.name for f in model_admin.model._meta.get_fields() if secret.search(f.name)}
    return hidden


def _secret_form_fields(model_admin: Any, request: HttpRequest) -> set[str]:
    """The fields the admin's forms show as a password or a secret: each model field's form field (what
    `formfield_for_dbfield` gives, whoever asks), the fields its forms declare (Django's user forms) and the fields of
    its add and change forms as made (an `__init__` may change a widget)."""
    found = {
        field.name for field in model_admin.opts.concrete_fields
        if _is_secret(model_admin.formfield_for_dbfield(field, request))
    }  # fmt: skip
    for form in (model_admin.form, getattr(model_admin, "add_form", None)):
        found |= {name for name, field in getattr(form, "declared_fields", {}).items() if _is_secret(field)}
    for change in (False, True):
        made = form_class(model_admin, request, None, change=change)
        if made is not None:
            found |= {name for name, field in made().fields.items() if _is_secret(field)}
    return found


def _is_secret(form_field: Any) -> bool:
    from django.contrib.auth.forms import ReadOnlyPasswordHashField, ReadOnlyPasswordHashWidget  # noqa: PLC0415
    from django.forms import PasswordInput  # noqa: PLC0415

    from superapp.apps.admin_portal.widgets import PasswordToggleWidget, SecretInput, SecretTextarea  # noqa: PLC0415

    if form_field is None:
        return False
    widgets = (PasswordInput, ReadOnlyPasswordHashWidget, SecretInput, SecretTextarea, PasswordToggleWidget)
    return isinstance(form_field, ReadOnlyPasswordHashField) or isinstance(form_field.widget, widgets)


def settable_fields(model_admin: Any, request: HttpRequest) -> set[str]:
    """What this person may set in some row: their add form's fields and the change form's (a record's own read-only
    fields narrow it row by row)."""
    found: set[str] = set()
    if model_admin.has_add_permission(request):
        found |= set(form_fields(model_admin, request, None, change=False))
    if model_admin.has_change_permission(request):
        found |= set(form_fields(model_admin, request, None, change=True))
    return found


def form_class(model_admin: Any, request: HttpRequest, obj: Any, *, change: bool) -> Any:
    """The person's form for a row, or None when the admin's form can't be built (its own pages can't either)."""
    try:
        return model_admin.get_form(request, obj, change=change)
    except FieldError:
        return None


def form_fields(model_admin: Any, request: HttpRequest, obj: Any, *, change: bool) -> set[str]:
    made = form_class(model_admin, request, obj, change=change)
    return settable_in(made()) if made is not None else set()


def settable_in(form: Any) -> set[str]:
    """The fields a form, as made (for a record, `__init__` run), lets the person set: those it shows, not disabled
    (Django's password hash field, a field `get_form` or `__init__` locks), and no password or secret."""
    if form is None:
        return set()
    return {name for name, field in form.fields.items() if not field.disabled and not _is_secret(field)}


class AccessMixin:
    """The module's rules on a resource; `held_to_access` sets the admin and the request."""

    portal_admin: Any
    portal_request: Any
    fields: Any
    _meta: Any

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)  # type: ignore[call-arg]
        admin, request = self.portal_admin, self.portal_request
        seen, hidden = seen_fields(admin, request), hidden_fields(admin, request)
        model = admin.model
        self.fields = OrderedDict(
            (name, field) for name, field in self.fields.items() if _shown(model, name, field, seen, hidden)
        )
        self._row_writable: set[str] = set()
        self.ignored_columns: list[str] = []

    # --- which columns -------------------------------------------------------------------------------------------
    def _known(self, names: Any) -> tuple[str, ...]:
        known = set(self.fields) | {field.column_name for field in self.fields.values()}
        return tuple(name for name in names if name in known)

    def get_export_order(self) -> tuple[str, ...]:
        return self._known(super().get_export_order())  # type: ignore[misc]

    def get_import_order(self) -> tuple[str, ...]:
        return self._known(super().get_import_order())  # type: ignore[misc]

    def get_import_fields(self) -> list[Any]:
        """The columns this person may set in some row, and the key: the import's column list and template."""
        ids = self.get_import_id_fields()  # type: ignore[attr-defined]
        keys = {self.fields[name].column_name for name in ids if name in self.fields}
        found = super().get_import_fields()  # type: ignore[misc]
        return [field for field in found if self._sets(field) in self._settable or field.column_name in keys]

    def _sets(self, field: Any) -> str | None:
        return model_field_name(self.portal_admin.model, field.attribute)

    @cached_property
    def _settable(self) -> set[str]:
        return settable_fields(self.portal_admin, self.portal_request)

    def get_queryset(self) -> Any:
        """The rows an import finds by their key: the admin's rows for this person."""
        scope = self.portal_admin.get_queryset(self.portal_request)
        return super().get_queryset().filter(pk__in=scope.values("pk"))  # type: ignore[misc]

    # --- each row ------------------------------------------------------------------------------------------------
    def import_instance(self, instance: Any, row: Any, **kwargs: Any) -> None:
        """The row checked as the module says; its values set through the person's form for it."""
        admin, request = self.portal_admin, self.portal_request
        new = instance._state.adding
        allowed = admin.has_add_permission(request) if new else admin.has_change_permission(request, instance)
        if not allowed:
            name = admin.opts.verbose_name
            raise ValidationError(_("You may not add a %(name)s.") % {"name": name} if new else
                                  _("You may not change this %(name)s.") % {"name": name})  # fmt: skip
        row_form = form_class(admin, request, None if new else instance, change=not new)
        made = row_form(instance=instance) if row_form is not None else None
        values, errors = self._row_values(instance, row, settable_in(made), new)
        self._row_writable = set(values)  # many-to-many too (import_field)
        if values:
            errors.update(_clean_through(row_form, instance, values))
        if errors:
            raise ValidationError(errors)

    def _row_values(self, instance: Any, row: Any, writable: set[str], new: bool) -> tuple[dict, dict]:
        """(what the row sets, its problems): the writable columns' values, and a refusal for each other column whose
        value isn't the row's."""
        keys = set(self.get_import_id_fields())  # type: ignore[attr-defined]
        values: dict[str, Any] = {}
        errors: dict[str, Any] = {}
        for name, field in self.fields.items():
            if field.readonly or not field.attribute or field.column_name not in row:
                continue
            sets = self._sets(field) or field.attribute
            try:
                value = field.clean(row)
            except ObjectDoesNotExist:  # a related record's key that names none
                errors[sets] = ValidationError(ModelChoiceField.default_error_messages["invalid_choice"])
                continue
            except ValueError as exc:
                errors[sets] = ValidationError(str(exc))
                continue
            if sets in writable:
                values[sets] = value
            elif row[field.column_name] not in (None, "") and not _same(field.get_value(instance), value):
                errors[sets] = self._refusal(name in keys, new)
        return values, errors

    def _refusal(self, is_key: bool, new: bool) -> str:
        kind = self.portal_admin.opts.verbose_name
        if is_key and new:
            return _("No %(name)s with this key that you may change. Leave it empty to add one.") % {"name": kind}
        if new:
            return _("This can't be set on a new %(name)s.") % {"name": kind}
        return _("This can't be changed on this %(name)s.") % {"name": kind}

    def import_field(self, field: Any, instance: Any, row: Any, is_m2m: bool = False, **kwargs: Any) -> None:
        """Only what the person's form for the row sets (django-import-export calls this for many-to-many fields)."""
        if self._sets(field) in self._row_writable:
            super().import_field(field, instance, row, is_m2m, **kwargs)  # type: ignore[misc]

    def delete_instance(self, instance: Any, row: Any, **kwargs: Any) -> None:
        if not self.portal_admin.has_delete_permission(self.portal_request, instance):
            name = self.portal_admin.opts.verbose_name
            raise ValidationError(_("You may not delete this %(name)s.") % {"name": name})
        super().delete_instance(instance, row, **kwargs)  # type: ignore[misc]

    # --- columns the import doesn't take -------------------------------------------------------------------------
    def before_import(self, dataset: Any, **kwargs: Any) -> None:
        taken = {field.column_name for field in self.fields.values() if not field.readonly}
        self.ignored_columns = [str(header) for header in dataset.headers or () if header not in taken]
        super().before_import(dataset, **kwargs)  # type: ignore[misc]

    def after_import(self, dataset: Any, result: Any, **kwargs: Any) -> None:
        super().after_import(dataset, result, **kwargs)  # type: ignore[misc]
        result.ui_ignored_columns = self.ignored_columns


def model_field_name(model: Any, attribute: str | None) -> str | None:
    """The model field a resource column sets, by its name ("customer" for django-import-export's "customer_id"), or
    None (a value of a related record, a method)."""
    if not attribute or "__" in attribute:
        return None
    try:
        return str(model._meta.get_field(attribute).name)
    except FieldDoesNotExist:
        return None


def _shown(model: Any, name: str, field: Any, seen: set[str], hidden: set[str]) -> bool:
    """Whether a resource column is one the person sees: a model field's column when they see that field (a related
    record's value when they see the relation); a column of the resource's own unless it is named after a hidden one."""
    first = model_field_name(model, (field.attribute or name).split("__")[0])
    if first is None:
        return name not in hidden
    return first in seen


def _same(current: Any, value: Any) -> bool:
    """Whether an imported value is what the row holds (records by their key, many-to-many as a set)."""
    if hasattr(current, "all"):
        return {item.pk for item in current.all()} == {getattr(item, "pk", item) for item in value or ()}
    return getattr(current, "pk", current) == getattr(value, "pk", value)


def _clean_through(row_form: Any, instance: Any, values: dict[str, Any]) -> dict[str, Any]:
    """The person's form for the row cleaning the row's values as it cleans what the page posts: each field the row
    sets, cleaned as Django cleans a disabled field (its value as the initial), the form's own checks and the model's;
    the form's other fields are left out. Only fields the form made for this row leaves enabled are cleaned so: one
    it disables now is refused, never its flag overridden. Its problems by field; the instance holds the values."""
    form = row_form(data={}, files={}, instance=instance, initial=values)
    locked = {name for name in values if name not in form.fields or form.fields[name].disabled}
    for name in list(form.fields):
        if name in values and name not in locked:
            form.fields[name].disabled = True
        else:
            del form.fields[name]
    errors = {} if form.is_valid() else dict(form.errors.as_data())
    return {**errors, **{name: [ValidationError(_("This can't be changed here."))] for name in locked}}
