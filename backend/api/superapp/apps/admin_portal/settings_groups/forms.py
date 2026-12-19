"""A settings group's forms (its page, views.py): a ModelForm per section (the fields of one fieldset), with the admin's
widgets (unfold's), whose secret fields never show their value. Yes/no fields are checkboxes: they apply with their
section's Save, and switches are only for settings that apply at once (DESIGN_SYSTEM.md §15)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django import forms
from django.db import models
from django.forms.models import modelform_factory
from django.utils.module_loading import import_string
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin
from unfold.widgets import UnfoldAdminPasswordWidget, UnfoldBooleanWidget

if TYPE_CHECKING:
    from django.http import HttpRequest

    from .models import SettingsGroup

CLEAR_PREFIX = "clear__"


class SettingsGroupForm(forms.ModelForm):
    """A group's form. A secret field is an empty password input: left empty, it keeps the stored value; its
    "Remove" box empties it. A save that changes where a secret is sent (the group's ``secret_destinations``) removes
    the stored secret unless it types a new one, also when the secret is in another section's form."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        group = type(self.instance)
        for name in getattr(group, "secret_fields", ()):
            if name not in self.fields:
                continue
            field = self.fields[name]
            is_set = bool(getattr(self.instance, name, ""))
            field.required = False
            field.widget = UnfoldAdminPasswordWidget(render_value=False)
            field.widget.attrs["autocomplete"] = "new-password"
            field.widget.attrs["placeholder"] = str(_("Set: leave empty to keep it") if is_set else _("Not set"))
            field.is_secret = True
            field.is_set = is_set
            if is_set:
                clear = forms.BooleanField(
                    label=_("Remove the stored %(field)s") % {"field": field.label.lower()},
                    required=False,
                    widget=UnfoldBooleanWidget,
                )
                clear.is_clear_box = True
                self.fields[f"{CLEAR_PREFIX}{name}"] = clear

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean()
        group = type(self.instance)
        typed = {name for name in getattr(group, "secret_fields", ()) if cleaned.get(name)}
        for name in getattr(group, "secret_fields", ()):
            if name not in self.fields:
                continue
            if cleaned.get(f"{CLEAR_PREFIX}{name}"):
                cleaned[name] = ""
            elif not cleaned.get(name):
                cleaned[name] = self.initial.get(name, "")
        for name in self.secrets_sent_elsewhere() - typed:
            setattr(self.instance, name, "")  # also when another section's form holds the secret
            if name in self.fields:
                cleaned[name] = ""
        return cleaned

    def secrets_sent_elsewhere(self) -> set[str]:
        """The secrets whose destination this save changes."""
        destinations = getattr(type(self.instance), "secret_destinations", {})
        changed = set(self.changed_data)
        return {name for name, fields in destinations.items() if changed & set(fields)}

    def secret_states(self) -> dict[str, bool]:
        group = type(self.instance)
        return {name: bool(getattr(self.instance, name, "")) for name in getattr(group, "secret_fields", ())}


def form_class(
    group: type[SettingsGroup], request: HttpRequest, fields: list[str] | None = None
) -> type[forms.ModelForm]:
    """The group's form class for ``fields`` (default: every field of its page): its own ``settings_form`` or one made
    from its fields, with the admin's widgets."""
    from ..sites import superapp_admin_site  # noqa: PLC0415

    base = group.settings_form
    if isinstance(base, str):
        base = import_string(base)
    base = base or SettingsGroupForm
    admin = ModelAdmin(group, superapp_admin_site)

    def formfield(db_field: Any, **kwargs: Any) -> Any:
        if isinstance(db_field, models.BooleanField):
            kwargs.setdefault("widget", UnfoldBooleanWidget)
        return admin.formfield_for_dbfield(db_field, request, **kwargs)

    return modelform_factory(group, form=base, fields=fields or group.page_fields(), formfield_callback=formfield)


def build_form(
    group: type[SettingsGroup],
    request: HttpRequest,
    instance: SettingsGroup,
    data: Any = None,
    fields: list[str] | None = None,
) -> forms.ModelForm:
    """The form of ``fields`` (one section's; default: the whole page), read only without the change permission."""
    form = form_class(group, request, fields)(data=data, instance=instance, prefix=group.key())
    if not group.may_change(request.user):
        for field in form.fields.values():
            field.disabled = True
    return form
