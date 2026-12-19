"""Chips for the lookups a list accepted that no list filter covers (themes/dashboard/DESIGN_SYSTEM.md §9 Chip).

A link such as a customer's "View all payments" opens the payments list with `?customer__id__exact=12`: Django's
ChangeList filters by it (ModelAdmin.lookup_allowed), but no filter spec shows it. Each such lookup gets a chip
that reads "Customer | Jane Diaz" and whose × removes it. A related record's name comes through its own admin's
queryset for this request, and only for records the person may view (otherwise the value as typed), so nothing
leaks.
"""

from __future__ import annotations

from typing import Any

from django.contrib.admin.views.main import PAGE_VAR
from django.core.exceptions import FieldDoesNotExist, ValidationError
from django.db.models.constants import LOOKUP_SEP
from django.utils.text import capfirst
from django.utils.translation import gettext as _

SYMBOLS = {"gt": ">", "gte": "≥", "lt": "<", "lte": "≤"}
TRUE = ("1", "true", "True", "yes")


def walk(model: Any, key: str) -> tuple[list[Any], str]:
    """The fields a lookup goes through and its operator: customer__id__exact -> ([customer, id], "exact")."""
    fields: list[Any] = []
    opts = model._meta
    parts = key.split(LOOKUP_SEP)
    for index, part in enumerate(parts):
        try:
            found = opts.get_field(part)
        except FieldDoesNotExist:
            return fields, LOOKUP_SEP.join(parts[index:])
        fields.append(found)
        if found.is_relation and found.related_model is not None:
            opts = found.related_model._meta
        elif index < len(parts) - 1:
            return fields, LOOKUP_SEP.join(parts[index + 1 :])
    return fields, "exact"


def _named(fields: list[Any]) -> list[Any]:
    """The fields that name the chip: a relation's own key at the end ("customer__id") adds nothing."""
    if len(fields) > 1 and fields[-2].is_relation:
        last, relation = fields[-1], fields[-2]
        if last.primary_key or last is getattr(relation, "target_field", None):
            return fields[:-1]
    return fields


def _label(field: Any) -> str:
    return str(getattr(field, "verbose_name", None) or field.related_model._meta.verbose_name)


def _values(raw: str, operator: str) -> list[str]:
    return [v for v in raw.split(",") if v] if operator == "in" else [raw]


def _record_names(cl: Any, relation: Any, values: list[str]) -> list[str]:
    """The related records' names through their admin's queryset for this request; a value the person may not see
    (or that names no record) stays as typed."""
    related_admin = cl.model_admin.admin_site._registry.get(relation.related_model)
    if related_admin is None or not related_admin.has_view_permission(cl.request):
        return values
    target = getattr(relation, "target_field", None) or relation.related_model._meta.pk
    try:
        found = related_admin.get_queryset(cl.request).filter(**{f"{target.attname}__in": values})
        names = {
            str(getattr(record, target.attname)): str(record)
            for record in found
            if related_admin.has_view_permission(cl.request, record)
        }
    except (ValueError, TypeError, ValidationError):
        return values
    return [names.get(value, value) for value in values]


def _words(cl: Any, fields: list[Any], operator: str, raw: str) -> str:
    """The lookup's value in words: record names, choice labels, Yes/No, "≥ 10", "empty"."""
    if operator == "isnull":
        return _("empty") if raw in TRUE else _("not empty")
    values = _values(raw, operator)
    named = _named(fields)
    last = named[-1]
    if last.is_relation and operator in ("exact", "in"):
        values = _record_names(cl, last, values)
    elif getattr(last, "flatchoices", None):
        labels = {str(key): str(label) for key, label in last.flatchoices}
        values = [labels.get(value, value) for value in values]
    elif last.get_internal_type() == "BooleanField":
        values = [_("Yes") if value in TRUE else _("No") for value in values]
    shown = ", ".join(values)
    return f"{SYMBOLS[operator]} {shown}" if operator in SYMBOLS else shown


def chip(cl: Any, key: str) -> dict[str, Any] | None:
    """The chip of one lookup the ChangeList filters by ("Customer | Jane Diaz", × removes it)."""
    fields, operator = walk(cl.model, key)
    if not fields:
        return None
    title = capfirst(" ".join(_label(field) for field in _named(fields)))
    return {
        "title": title,
        "active": True,
        "value": _words(cl, fields, operator, str(cl.params.get(key, ""))),
        "choices": [],
        "more": False,
        "sheet": False,
        "fixed": True,
        "remove": cl.get_query_string(remove=[key, PAGE_VAR]),
    }


def chips(cl: Any, keys: list[str]) -> list[dict[str, Any]]:
    return [found for found in (chip(cl, key) for key in keys) if found]
