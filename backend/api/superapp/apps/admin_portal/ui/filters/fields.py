"""The theme's list filters: Django FieldListFilters whose parameters are plain lookups (`?created__date__gte=
2026-12-05&status__in=paid,open`), so the ChangeList applies them as Django does (lookup_allowed, the field's own
conversion, IncorrectLookupParameters on a bad value). Each says how the Filter popover draws it (`ui_kind`) and what
its pill reads (`ui_value`).

DateFilter     is in the last N days / is equal to / is between / is on or after / is before or on:
               <field>[__date]__gte, __lte (ISO dates; a date and time field compares its date in the site's zone)
NumberFilter   is equal to / is between / is greater than / is less than: __exact, __gte + __lte, __gt, __lt
ChoicesFilter  one or more of the field's choices, as boxes: __in (and __exact, as Django's own filter writes it)
BooleanFilter  Yes / No (/ Empty): __exact, __isnull
RelatedFilter  records of a foreign key, found with the related admin's search: <fk>__<to field>__in (and
               __exact, as a "View all" link writes it), <fk>__isnull; names only of records the person may view
TextFilter     contains / is equal to: __icontains, __iexact

`filter_for(field)` picks the class for a model field; the theme's list uses it for every bare name in
`list_filter` and for Django's own Date / Choices / Boolean / Related filters named there (`ui_filters = False`
keeps an admin's filters as Django draws them).
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any, ClassVar

from django.contrib.admin import (
    BooleanFieldListFilter,
    ChoicesFieldListFilter,
    DateFieldListFilter,
    FieldListFilter,
    RelatedFieldListFilter,
)
from django.contrib.admin.options import IncorrectLookupParameters
from django.contrib.admin.utils import NotRelationField, get_model_from_relation
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, ngettext

from superapp.apps.admin_portal.components.inputs.date_range_picker import day_label, parse_date, periods, range_label

if TYPE_CHECKING:
    from django.http import HttpRequest

# Periods a date filter's pill names instead of the dates ("Last 7 days").
NAMED_PERIODS = ("today", "yesterday", "last_7_days", "last_30_days", "last_4_weeks", "last_3_months", "last_6_months",
                 "last_12_months", "month_to_date", "quarter_to_date", "year_to_date", "last_month")  # fmt: skip
# A pill lists this many values, then "+2".
PILL_VALUES = 2
TRUE = ("1", "true", "True", "yes", "on")


def last(values: Any) -> str:
    """A parameter's last value (Django keeps them as lists)."""
    if isinstance(values, list | tuple):
        values = values[-1] if values else ""
        if isinstance(values, list | tuple):  # __in: already split
            return ",".join(str(v) for v in values)
    return "" if values is None else str(values)


def many(values: Any) -> list[str]:
    """An __in parameter's values (Django splits them on commas), flattened."""
    found: list[str] = []
    for value in values if isinstance(values, list | tuple) else [values]:
        if isinstance(value, list | tuple):
            found.extend(str(v) for v in value)
        elif value not in (None, ""):
            found.extend(str(value).split(","))
    return [v for v in found if v]


def or_empty(queryset: Any, chosen: models.Q, empty: models.Q) -> Any:
    """The rows with one of the chosen values or none; a value the field can't take is Django's bad lookup."""
    try:
        return queryset.filter(chosen | empty)
    except (ValueError, ValidationError) as error:
        raise IncorrectLookupParameters(error) from error


def joined(labels: list[str]) -> str:
    """"Paid, Open" or "Paid, Open +3"."""
    shown = ", ".join(labels[:PILL_VALUES])
    return f"{shown} +{len(labels) - PILL_VALUES}" if len(labels) > PILL_VALUES else shown


class UIFieldFilter(FieldListFilter):
    """What the theme's filters share: parameters `<base>__<suffix>`, read back as strings."""

    ui_kind: ClassVar[str] = ""
    suffixes: ClassVar[tuple[str, ...]] = ()

    def __init__(self, field: Any, request: HttpRequest, params: Any, model: Any, model_admin: Any, field_path: str) -> None:
        self.base = self.lookup_base(field, field_path)
        self.request = request
        super().__init__(field, request, params, model, model_admin, field_path)
        self.title = getattr(field, "verbose_name", field_path)

    def lookup_base(self, field: Any, field_path: str) -> str:
        return field_path

    def name(self, suffix: str) -> str:
        return f"{self.base}__{suffix}"

    def expected_parameters(self) -> list[str]:
        return [self.name(suffix) for suffix in self.suffixes]

    def value(self, suffix: str) -> str:
        return last(self.used_parameters.get(self.name(suffix)))

    def values(self, suffix: str) -> list[str]:
        return many(self.used_parameters.get(self.name(suffix)))

    def is_active(self) -> bool:
        return any(self.used_parameters.get(name) not in (None, "", []) for name in self.expected_parameters())

    def choices(self, changelist: Any) -> Any:
        # Django's filter templates read these; the popover draws the filter itself (ui/filters/popover.py).
        yield {
            "selected": not self.is_active(),
            "query_string": changelist.get_query_string(remove=self.expected_parameters()),
            "display": _("All"),
        }

    def ui_value(self) -> str:
        """The pill's words for what is applied ("" when nothing is)."""
        return ""

    def ui_state(self) -> dict[str, Any]:
        """What the popover's field view starts from (its operator and values)."""
        return {}


class DateFilter(UIFieldFilter):
    ui_kind = "date"
    suffixes = ("gte", "lte")

    def lookup_base(self, field: Any, field_path: str) -> str:
        return f"{field_path}__date" if isinstance(field, models.DateTimeField) else field_path

    def range(self) -> tuple[dt.date | None, dt.date | None]:
        return parse_date(self.value("gte")), parse_date(self.value("lte"))

    def ui_value(self) -> str:
        start, end = self.range()
        if not (start or end):
            return ""
        today = timezone.localdate()
        named = next((p.label for p in periods(NAMED_PERIODS, today) if (p.start, p.end) == (start, end)), None)
        if named:
            return named
        if start and not end and start <= today:
            days = (today - start).days + 1
            if days == 1:
                return str(_("Today"))
            return ngettext("Last %(count)d day", "Last %(count)d days", days) % {"count": days}
        if start and end and start == end:
            return day_label(start)
        if start and not end:
            return str(_("On or after %(day)s") % {"day": day_label(start)})
        if end and not start:
            return str(_("Before or on %(day)s") % {"day": day_label(end)})
        return range_label(start, end)

    def ui_state(self) -> dict[str, Any]:
        start, end = self.range()
        if start and end:
            op = "equal" if start == end else "between"
        elif start:
            op = "after"
        elif end:
            op = "before"
        else:
            op = "last"
        return {"op": op, "start": start.isoformat() if start else "", "end": end.isoformat() if end else ""}


class NumberFilter(UIFieldFilter):
    ui_kind = "number"
    suffixes = ("exact", "gte", "lte", "gt", "lt")

    def ui_value(self) -> str:
        exact, low, high = self.value("exact"), self.value("gte"), self.value("lte")
        if exact:
            return f"= {exact}"
        if low and high:
            return f"{low} – {high}"
        for suffix, sign in (("gte", "≥"), ("lte", "≤"), ("gt", ">"), ("lt", "<")):
            if self.value(suffix):
                return f"{sign} {self.value(suffix)}"
        return ""

    def ui_state(self) -> dict[str, Any]:
        if self.value("exact"):
            return {"op": "equal", "a": self.value("exact"), "b": ""}
        if self.value("gte") or self.value("lte"):
            return {"op": "between", "a": self.value("gte"), "b": self.value("lte")}
        if self.value("gt"):
            return {"op": "greater", "a": self.value("gt"), "b": ""}
        if self.value("lt"):
            return {"op": "less", "a": self.value("lt"), "b": ""}
        return {"op": "equal", "a": "", "b": ""}


class ChoicesFilter(UIFieldFilter):
    ui_kind = "choice"
    suffixes = ("in", "exact", "isnull")

    def options(self) -> list[tuple[str, str]]:
        found = [(str(key), str(label)) for key, label in self.field.flatchoices if key not in (None, "")]
        if self.field.null:
            found.append(("__empty__", str(_("Empty"))))
        return found

    def chosen(self) -> list[str]:
        picked = self.values("in") + ([self.value("exact")] if self.value("exact") else [])
        if self.value("isnull") in TRUE:
            picked.append("__empty__")
        return list(dict.fromkeys(picked))

    def queryset(self, request: HttpRequest, queryset: Any) -> Any:
        # "Empty" ticked with values: those values or no value (Django would AND the two lookups).
        if self.value("isnull") in TRUE and (self.values("in") or self.value("exact")):
            values = self.values("in") or [self.value("exact")]
            return or_empty(queryset, models.Q(**{f"{self.base}__in": values}), models.Q(**{f"{self.base}__isnull": True}))
        return super().queryset(request, queryset)

    def ui_value(self) -> str:
        labels = dict(self.options())
        return joined([labels.get(value, value) for value in self.chosen()])

    def ui_state(self) -> dict[str, Any]:
        return {"chosen": self.chosen(), "options": self.options()}


class BooleanFilter(UIFieldFilter):
    ui_kind = "boolean"
    suffixes = ("exact", "isnull")

    def options(self) -> list[tuple[str, str]]:
        found = [("1", str(_("Yes"))), ("0", str(_("No")))]
        if self.field.null:
            found.append(("__empty__", str(_("Empty"))))
        return found

    def chosen(self) -> str:
        if self.value("isnull") in TRUE:
            return "__empty__"
        exact = self.value("exact")
        if exact:
            return "1" if exact in TRUE else "0"
        return ""

    def ui_value(self) -> str:
        return dict(self.options()).get(self.chosen(), "")

    def ui_state(self) -> dict[str, Any]:
        return {"chosen": self.chosen(), "options": self.options()}


class TextFilter(UIFieldFilter):
    ui_kind = "text"
    suffixes = ("icontains", "iexact")

    def ui_value(self) -> str:
        if self.value("iexact"):
            return f"“{self.value('iexact')}”"
        if self.value("icontains"):
            return str(_("contains “%(text)s”") % {"text": self.value("icontains")})
        return ""

    def ui_state(self) -> dict[str, Any]:
        if self.value("iexact"):
            return {"op": "equal", "text": self.value("iexact")}
        return {"op": "contains", "text": self.value("icontains")}


class RelatedFilter(UIFieldFilter):
    """Records of a foreign key. The popover searches them with the related admin's own autocomplete view (its
    search_fields, its queryset, its view permission); without search fields it lists the first ones of that
    queryset. Not offered when the related model has no admin on this site or the person may not view it (applied
    by a link, it still shows, its values as typed)."""

    ui_kind = "related"
    suffixes = ("in", "exact")
    # Without search fields, the popover lists this many records.
    LISTED = 50

    def __init__(self, field: Any, request: HttpRequest, params: Any, model: Any, model_admin: Any, field_path: str) -> None:
        self.related_model = get_model_from_relation(field)
        self.target = field.target_field
        self.isnull_name = f"{field_path}__isnull"
        super().__init__(field, request, params, model, model_admin, field_path)
        site = model_admin.admin_site
        self.related_admin = site._registry.get(self.related_model)
        self.may_view = bool(self.related_admin and self.related_admin.has_view_permission(request))

    def lookup_base(self, field: Any, field_path: str) -> str:
        return f"{field_path}__{field.target_field.name}"

    def expected_parameters(self) -> list[str]:
        return [*super().expected_parameters(), f"{self.field_path}__isnull"]

    def has_output(self) -> bool:
        # Applied by a link, it stays visible (as typed: no names) so the person sees it and can remove it.
        return self.may_view or self.is_active()

    def chosen(self) -> list[str]:
        return list(dict.fromkeys(self.values("in") + ([self.value("exact")] if self.value("exact") else [])))

    def empty_chosen(self) -> bool:
        return bool(self.used_parameters.get(self.isnull_name) == [True])

    def queryset(self, request: HttpRequest, queryset: Any) -> Any:
        # "Empty" ticked with records: those records or none (Django would AND the two lookups).
        if self.empty_chosen() and self.chosen():
            return or_empty(queryset, models.Q(**{f"{self.base}__in": self.chosen()}), models.Q(**{self.isnull_name: True}))
        return super().queryset(request, queryset)

    def searchable(self) -> bool:
        return bool(self.may_view and self.related_admin.get_search_fields(self.request))

    def names(self, values: list[str]) -> dict[str, str]:
        """The records' names, through the related admin's queryset for this request, only for records the person
        may view (a value they may not see stays as typed)."""
        if not (self.may_view and values):
            return {}
        try:
            found = self.related_admin.get_queryset(self.request).filter(**{f"{self.target.attname}__in": values})
            return {
                str(getattr(record, self.target.attname)): str(record)
                for record in found[: len(values)]
                if self.related_admin.has_view_permission(self.request, record)
            }
        except (ValueError, TypeError):
            return {}

    def listed(self) -> list[tuple[str, str]]:
        """Without search fields: the first records the person may view."""
        if not self.may_view or self.searchable():
            return []
        records = self.related_admin.get_queryset(self.request)[: self.LISTED]
        return [
            (str(getattr(record, self.target.attname)), str(record))
            for record in records
            if self.related_admin.has_view_permission(self.request, record)
        ]

    def ui_value(self) -> str:
        chosen = self.chosen()
        names = self.names(chosen)
        labels = [names.get(value, value) for value in chosen]
        if self.empty_chosen():
            labels.append(str(_("Empty")))
        return joined(labels)

    def ui_state(self) -> dict[str, Any]:
        chosen = self.chosen()
        names = self.names(chosen)
        return {
            "chosen": [(value, names.get(value, value)) for value in chosen],
            "chosen_values": chosen,
            "listed": self.listed(),
            "searchable": self.searchable(),
            "empty": self.empty_chosen(),
            "nullable": bool(self.field.null),
        }


# Django's own filters a bare name (or the class named in list_filter) gets, and the theme's for each.
UPGRADES: dict[type, type] = {
    DateFieldListFilter: DateFilter,
    ChoicesFieldListFilter: ChoicesFilter,
    BooleanFieldListFilter: BooleanFilter,
    RelatedFieldListFilter: RelatedFilter,
}


def upgrade(model: Any, entry: Any) -> Any:
    """A list_filter entry with the theme's filter: a bare field name gets filter_for()'s, Django's own Date /
    Choices / Boolean / Related filter named for a field becomes the theme's; anything else stays as it is."""
    from django.contrib.admin.utils import get_fields_from_path  # noqa: PLC0415
    from django.core.exceptions import FieldDoesNotExist  # noqa: PLC0415

    if isinstance(entry, str):
        try:
            field = get_fields_from_path(model, entry)[-1]
        except (FieldDoesNotExist, NotRelationField):
            return entry
        found = filter_for(field)
        return (entry, found) if found is not None else entry
    if isinstance(entry, list | tuple) and len(entry) == 2 and isinstance(entry[1], type) and entry[1] in UPGRADES:  # noqa: PLR2004
        return (entry[0], UPGRADES[entry[1]])
    return entry


def filter_for(field: Any) -> type[UIFieldFilter] | None:
    """The theme's filter for a model field, or None (Django's own then)."""
    if getattr(field, "flatchoices", None):
        return ChoicesFilter
    if isinstance(field, models.BooleanField):
        return BooleanFilter
    if isinstance(field, models.DateField):
        return DateFilter
    if isinstance(field, models.ForeignKey | models.OneToOneField) and field.concrete:
        return RelatedFilter
    if isinstance(field, models.DecimalField | models.FloatField | models.IntegerField):
        return NumberFilter
    if isinstance(field, models.CharField | models.TextField | models.EmailField):
        return TextFilter
    return None


OPERATORS = {
    "date": [("last", gettext_lazy("is in the last")), ("equal", gettext_lazy("is equal to")),
             ("between", gettext_lazy("is between")), ("after", gettext_lazy("is on or after")),
             ("before", gettext_lazy("is before or on"))],
    "number": [("equal", gettext_lazy("is equal to")), ("between", gettext_lazy("is between")),
               ("greater", gettext_lazy("is greater than")), ("less", gettext_lazy("is less than"))],
    "text": [("contains", gettext_lazy("contains")), ("equal", gettext_lazy("is equal to"))],
}  # fmt: skip
