"""A Save writes only what the person changed.

A record page is open for minutes. Django compares what a Save posts with
the row *as it is at the Save*, so a field somebody else changed meanwhile
counts as "changed" by this person and is written back as their page showed
it: their change is lost.

So the page carries what it showed: one hidden field (`SEEN_FIELD`) with a
keyed digest of each form field's value as the row held it when the page was
drawn (`salted_hmac` over the record, the field and the value; a digest tells
nothing about a secret or a short value), signed (`django.core.signing`: a
damaged or foreign one counts as none). On Save, each field Django finds
changed is one of three:

- the row still holds what the page showed: the person changed it, written;
- the person posted what the page showed, the row changed since: someone
  else's change, kept as the row has it (left out of `cleaned_data` and
  `changed_data`, so neither the model, its many-to-many, a service nor the audit sees it);
- both changed it, differently: refused on that field, in words, with the
  value it has now; the page comes back with the person's value, and a
  second Save from it writes theirs (its digest of that field is the row's
  now).

A Save without the field (a page drawn before this, a script) is as before.
The digests only ever narrow what a Save writes: a made-up one can write
nothing the account may not write.

`seen_form(form_class)` gives a ModelForm class this behaviour; the record
pages (`SuperAppModelAdmin.get_form`) and the edit cards with an instance
(`UIEditCardsMixin`) use it, and both lock the row from the Save's read to
its write, so two Saves of one record take turns.
"""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from django import forms
from django.core import signing
from django.db import models, router, transaction
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext as _

if TYPE_CHECKING:
    from collections.abc import Iterable

# The hidden field a record page and an edit card post back.
SEEN_FIELD = "_ui_seen"
_SALT = "superapp.admin_portal.ui.seen"
_DIGEST_LENGTH = 24


def _when(value: dt.date | dt.time) -> str:
    if isinstance(value, dt.datetime) and value.tzinfo is not None:
        value = value.astimezone(dt.UTC)
    return value.isoformat()


def _plain(value: Any) -> Any:
    """A JSON-able value whose text is the same for equal values, however
    they came (the row's or what was posted)."""
    result: Any
    if value is None:
        result = ""
    elif isinstance(value, models.Model):
        result = str(value.pk)
    elif isinstance(value, bool | int | float | str):
        result = value
    elif isinstance(value, Decimal):
        result = str(value.normalize()) if value.is_finite() else str(value)
    elif isinstance(value, dt.date | dt.time):
        result = _when(value)
    elif isinstance(value, dict):
        result = {str(k): _plain(v) for k, v in value.items()}
    elif isinstance(value, list | tuple | set | frozenset | models.QuerySet):
        result = [_plain(v) for v in value]
    else:
        result = str(value)
    return result


def canonical(field: forms.Field, value: Any) -> str:
    """One text per value of `field`: the row's (its initial) and a posted one
    (`cleaned_data`) give the same text when they are the same value."""
    try:
        prepared = field.prepare_value(value)
    except (TypeError, ValueError, AttributeError):
        prepared = value
    plain = _plain(prepared)
    if isinstance(field, forms.ModelMultipleChoiceField) and isinstance(plain, list):
        plain = sorted(str(v) for v in plain)  # a set of rows: no order
    return json.dumps(plain, sort_keys=True, ensure_ascii=False, default=str)


def _digest(instance: models.Model, name: str, text: str) -> str:
    record = f"{instance._meta.label_lower}|{instance.pk}|{name}|{text}"
    return salted_hmac(_SALT, record, algorithm="sha256").hexdigest()[:_DIGEST_LENGTH]


def _record(instance: models.Model) -> list[str]:
    return [instance._meta.label_lower, str(instance.pk)]


def lock_row(model: type[models.Model], pk: Any, field: str | None = None) -> None:
    """Lock one row by its key (or by `field`, the unique field a request names the record by: the admin's checked
    `_to_field`) until the transaction ends (inside one only): the model's own table (`of=self`: a page's queryset
    may annotate counts, which FOR UPDATE refuses), before anything reads it."""
    using = router.db_for_write(model)
    if not transaction.get_connection(using).in_atomic_block:
        return
    try:
        lookup = model._meta.pk if field is None else model._meta.get_field(field)
        key = lookup.to_python(pk)
    except Exception:  # noqa: BLE001 - not a key of this table: nothing to lock
        return
    rows = model._base_manager.using(using).select_for_update(of=("self",))
    list(rows.filter(**{lookup.name: key}).values_list("pk", flat=True))


class SeenFormMixin:
    """The three cases of the module's docstring, for a bound ModelForm."""

    instance: models.Model
    fields: dict[str, forms.Field]
    data: Any
    cleaned_data: dict[str, Any]
    is_bound: bool

    # Field -> the row's digest now, for fields refused as changed by both.
    ui_conflicts: dict[str, str]

    def _ui_row_digests(self, names: Iterable[str]) -> dict[str, str]:
        found = {}
        for name in names:
            field = self.fields[name]
            initial = self[name].initial  # type: ignore[index]
            found[name] = _digest(self.instance, name, canonical(field, initial))
        return found

    def _ui_seen_posted(self) -> dict[str, str] | None:
        """The digests the page sent back, or None (none, damaged, another record's)."""
        if not self.is_bound or self.instance.pk is None:
            return None
        token = self.data.get(SEEN_FIELD) if hasattr(self.data, "get") else None
        if not token:
            return None
        try:
            found = signing.loads(str(token), salt=_SALT)
        except signing.BadSignature:
            return None
        if not isinstance(found, dict) or found.get("r") != _record(self.instance):
            return None
        digests = found.get("d")
        return {str(k): str(v) for k, v in digests.items()} if isinstance(digests, dict) else None

    def ui_seen_token(self) -> str:
        """What this page shows, for its hidden field ("" on a new record).
        After a Save that came back (errors): what the page that was posted
        had seen, the refused fields as the row holds them now."""
        if self.instance.pk is None:
            return ""
        digests = self._ui_row_digests(self.fields)
        posted = self._ui_seen_posted()
        if posted is not None:
            digests = {**digests, **{k: v for k, v in posted.items() if k in digests}}
            digests.update(getattr(self, "ui_conflicts", {}))
        return signing.dumps({"r": _record(self.instance), "d": digests}, salt=_SALT,
                             compress=True)  # fmt: skip

    def _ui_apply_seen(self) -> None:
        self.ui_conflicts = {}
        seen = self._ui_seen_posted()
        if seen is None:
            return
        changed: list[str] = self.changed_data  # type: ignore[attr-defined]
        for name in list(changed):
            if name not in seen or name not in self.cleaned_data:
                continue  # not on the page that was posted, or invalid: as before
            field = self.fields[name]
            row = self._ui_row_digests([name])[name]
            if row == seen[name]:
                continue  # unchanged since the page was drawn: the person's change
            posted = _digest(self.instance, name, canonical(field, self.cleaned_data[name]))
            if posted == seen[name]:  # someone else's change: the row keeps it
                changed.remove(name)
                self._ui_keep_row(name)
                continue
            self.ui_conflicts[name] = row
            self.add_error(name, _conflict(field, self[name].initial))  # type: ignore[attr-defined,index]

    def _ui_keep_row(self, name: str) -> None:
        """`cleaned_data[name]` becomes the row's value (a page's own save code
        may read every field); one that can't be had is left out (the model's
        save then leaves the row's)."""
        try:
            model_field = self.instance._meta.get_field(name)
        except Exception:  # noqa: BLE001 - a field of the form only
            model_field = None
        try:
            if model_field is not None and model_field.many_to_many:
                self.cleaned_data[name] = getattr(self.instance, name).all()
            elif model_field is not None and model_field.concrete:
                self.cleaned_data[name] = getattr(self.instance, name)
            else:
                field = self.fields[name]
                self.cleaned_data[name] = field.clean(field.prepare_value(self[name].initial))  # type: ignore[index]
        except Exception:  # noqa: BLE001 - not to be had as a posted value: left out
            self.cleaned_data.pop(name, None)

    def _post_clean(self) -> None:
        self._ui_apply_seen()
        super()._post_clean()  # type: ignore[misc]


def _shown_rows(field: forms.ModelChoiceField[Any], value: Any) -> str:
    many = isinstance(field, forms.ModelMultipleChoiceField)
    keys = [getattr(v, "pk", v) for v in (value or [])] if many else [getattr(value, "pk", value)]
    keys = [k for k in keys if k not in (None, "")]
    if not keys:
        return ""
    rows = field.queryset.filter(pk__in=keys) if field.queryset is not None else []
    found = {str(r.pk): str(r) for r in rows}
    return ", ".join(sorted(found.get(str(k), str(k)) for k in keys))


def _shown(field: forms.Field, value: Any) -> str | None:
    """The value as a person reads it, or None when the page must not show it."""
    widget = field.widget
    shown: str | None
    if isinstance(widget, forms.PasswordInput) or getattr(widget, "input_type", "") == "password":
        shown = None
    elif isinstance(field, forms.ModelChoiceField):
        shown = _shown_rows(field, value)
    elif isinstance(field, forms.ChoiceField):
        choices: Any = field.choices
        labels = {str(k): str(v) for k, v in choices if not isinstance(v, list | tuple)}
        shown = labels.get(str(value), "" if value is None else str(value))
    elif isinstance(field, forms.BooleanField):
        shown = _("Yes") if value else _("No")
    else:
        prepared = field.prepare_value(value)
        if isinstance(prepared, list | tuple):
            shown = ", ".join(str(v) for v in prepared)
        else:
            shown = "" if prepared is None else str(prepared)
    return shown


def _conflict(field: forms.Field, value: Any) -> str:
    shown = _shown(field, value)
    if shown is None:
        return _("Someone changed this while you had the page open. Save again to keep yours.")
    if shown == "":
        return _("Someone emptied this while you had the page open. Save again to keep yours.")
    return _(
        "Someone changed this while you had the page open: it is now “%(value)s”. " "Save again to keep yours."
    ) % {"value": shown if len(shown) <= 200 else shown[:199] + "…"}


def seen_form(form_class: type[forms.BaseForm]) -> type[forms.BaseForm]:
    """`form_class` with the Save rule of this module (a ModelForm only;
    anything else comes back as it is)."""
    if not issubclass(form_class, forms.BaseModelForm) or issubclass(form_class, SeenFormMixin):
        return form_class
    names = {"__module__": form_class.__module__}
    made = type(form_class.__name__, (SeenFormMixin, form_class), names)
    # The fields as the class had them (an admin's mixins change them after the
    # metaclass made them; a new class would make them again from the model).
    made.base_fields = form_class.base_fields  # type: ignore[attr-defined]
    made.declared_fields = getattr(form_class, "declared_fields", {})  # type: ignore[attr-defined]
    return made
