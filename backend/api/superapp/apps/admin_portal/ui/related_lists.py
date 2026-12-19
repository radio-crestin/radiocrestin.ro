"""A record page's related lists (`ui_related`, ui/record.py related_modules): a list in an order of its own, and rows
removed from it. Both are options of the same entry (themes/dashboard/DESIGN_SYSTEM.md §8 Detail):

    class StationGroupAdmin(SuperAppModelAdmin):
        ui_related = (
            ("station_to_station_groups", {
                "title": _("Stations"),
                "columns": ("station", "country"),
                "order_field": "position",  # an integer, float or decimal field of the related model
                "remove": True,             # a box per row and "Remove"
            }),
        )

`order_field` makes it an ordered list:
- every row shows, in that field's order (rows without a number last, then by key): no "N results";
- whoever may change the related records drags a row by its handle (mouse, touch or pen) or moves it with the arrow
  keys on the handle (Home and End: to the top or the bottom); while the new order isn't saved, leaving the page asks
  first. "Save order" sends the whole order in one POST (`<record>/related/<accessor>/order/`, `reorder`): in one
  transaction this record's rows are locked and the ones the related admin's `get_queryset` shows are numbered 1, 2,
  3 … again (float, decimal or integer alike); a row whose number changes is saved alone
  (`save(update_fields=[order_field])`: its signals run), only if its admin lets this person change it, so the order
  field may not be unique per record (two rows swapping places hold one number for a moment). The record's history
  and audit trail name the rows that moved, not those that only made room (`moved_rows`), through the record admin's
  `log_change`, as an inline's edit is written;
- its first column opens the row's page, or for a link row the record it links (the station), when this person may
  view it; the row's "…" has the row's own actions;
- "Add <thing>" under the list opens the related admin's add form in a dialog with this record filled in and locked
  (a form whose widgets bring scripts opens as a page and comes back here); the order field isn't asked there: the
  new row goes last (`place_last`, from the related admin's `save_form`, so a `save_model` of the admin's own still
  gets it). A link row (one with a second foreign key, to a station) is named after that record: "Add station",
  "Remove 2 stations?"; its picker is the theme's searchable one (type to find a station), and when the pair is
  unique (a UniqueConstraint or unique_together of the two keys) it leaves out the stations the group has already
  (`linked_already`, any add form with a locked record).

`remove: True` gives whoever may delete the related records a box per row (and one for all); "Remove" asks in a small
dialog that names how many and which (Cancel focused; the boxes stay ticked when it is cancelled), then deletes those
rows through the related admin as its own "Delete selected" does (`get_deleted_objects`: not while other records
need them; `log_deletions` and `delete_queryset`: its history, audit trail and own delete), never anything else: a link
row goes, its station stays.

Both views are the record admin's (ui/record_views.py `related_order`, `related_remove`): signed-in staff, CSRF, POST
for every change, the record from the admin's `get_object` (its scoping), only this record's rows and only those the
related admin's queryset lets this person see; another record's row is refused (400). Without the permission the
controls aren't drawn and the views refuse (403). `manage.py check` says when an entry names no reverse relation of
the model or its `order_field` is no number field of the related model (admin_portal.E301, E302).
"""

from __future__ import annotations

import bisect
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from django import forms
from django.core import checks
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.http import Http404
from django.utils.text import capfirst
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

if TYPE_CHECKING:
    from django.http import HttpRequest

NUMBERS = (models.IntegerField, models.FloatField, models.DecimalField)  # IntegerField: Small-, Big-, Positive- too
STALE = gettext_lazy("This list changed since the page loaded. Reload the page and try again.")


@dataclass(frozen=True)
class RelatedList:
    """One entry of a record admin's `ui_related`: a reverse relation and its options."""

    index: int
    accessor: str
    options: Mapping[str, Any]
    relation: Any

    @property
    def key(self) -> str:
        return f"related-{self.index}"

    @property
    def model(self) -> Any:
        return self.relation.related_model

    @property
    def fk(self) -> Any:
        """The related model's field that points at the record."""
        return self.relation.field

    @property
    def order_field(self) -> str:
        return str(self.options.get("order_field") or "")

    @property
    def removable(self) -> bool:
        return bool(self.options.get("remove"))

    @property
    def far(self) -> Any:
        """A link row's other foreign key (StationToStationGroup's `station`): the related model's one foreign key
        besides the record's; None when it has none or several."""
        others = [found for found in self.model._meta.concrete_fields
                  if isinstance(found, models.ForeignKey) and found is not self.fk]  # fmt: skip
        return others[0] if len(others) == 1 else None

    def things(self, count: int) -> str:
        """What a row is called, for `count` of them: a link row by the record it links ("station", "stations"),
        any other by its own model's names."""
        opts = (self.far.related_model if self.far is not None else self.model)._meta
        return str(opts.verbose_name if count == 1 else opts.verbose_name_plural)


def reverse_relation(model: Any, accessor: str) -> Any:
    for relation in model._meta.related_objects:
        if relation.get_accessor_name() == accessor:
            return relation
    raise FieldDoesNotExist(f"{model.__name__} has no reverse relation named {accessor!r} (ui_related).")


def related_lists(model_admin: Any) -> list[RelatedList]:
    """The admin's `ui_related` entries: an accessor ("payments"), or (accessor, {options})."""
    found = []
    for index, entry in enumerate(getattr(model_admin, "ui_related", ()) or (), start=1):
        accessor, options = (entry, {}) if isinstance(entry, str) else entry
        found.append(RelatedList(index, accessor, dict(options), reverse_relation(model_admin.model, accessor)))
    return found


def resolve(model_admin: Any, request: HttpRequest, accessor: str) -> tuple[RelatedList, Any]:
    """The entry named `accessor` and its related admin, for whoever may view those records (else 404)."""
    for entry in related_lists(model_admin):
        if entry.accessor != accessor:
            continue
        related_admin = model_admin.admin_site._registry.get(entry.model)
        if related_admin is None or not related_admin.has_view_permission(request):
            break
        return entry, related_admin
    raise Http404


def rows(related_admin: Any, request: HttpRequest, entry: RelatedList, parent: Any) -> Any:
    """The record's related rows as the related admin's own queryset gives them (its scoping), in the list's order."""
    queryset = related_admin.get_queryset(request).filter(**{entry.fk.name: parent})
    return queryset.order_by(*ordering(entry)) if entry.order_field else queryset


def ordering(entry: RelatedList) -> list[Any]:
    return [models.F(entry.order_field).asc(nulls_last=True), "pk"]


# --- Order ----------------------------------------------------------------------------------------------------------


class OrderForm(forms.Form):
    """A list's new order: its rows' keys from top to bottom (a JSON list), each one of the shown rows, once."""

    order = forms.JSONField()

    def __init__(self, *args: Any, keys: list[str], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.keys = set(keys)

    def clean_order(self) -> list[str]:
        value = self.cleaned_data["order"]
        if not isinstance(value, list) or not all(isinstance(key, str | int) and not isinstance(key, bool) for key in value):
            raise forms.ValidationError(STALE)
        wanted = [str(key) for key in value]
        if len(set(wanted)) != len(wanted) or not set(wanted) <= self.keys:
            raise forms.ValidationError(STALE)
        return wanted


def lock(entry: RelatedList, parent: Any) -> dict[Any, Any]:
    """This record's rows, locked until the transaction ends (in key order: two saves never wait on each other)."""
    manager = entry.model._default_manager
    return {row.pk: row for row in manager.select_for_update().filter(**{entry.fk.name: parent}).order_by("pk")}


def reorder(  # noqa: PLR0913 - the request's parts
    related_admin: Any, request: HttpRequest, entry: RelatedList, parent: Any, locked: dict[Any, Any], wanted: list[str]
) -> list[Any]:
    """Numbers the shown rows 1, 2, 3 … in the order wanted (those it doesn't name keep their order after it) and
    saves each row whose number changes; inside the caller's transaction, with this record's rows `lock`ed. Returns
    the rows that moved (`moved_rows`: what the history names). A row its admin doesn't let this person change:
    PermissionDenied, nothing saved."""
    from django.core.exceptions import PermissionDenied  # noqa: PLC0415

    shown = [pk for pk in rows(related_admin, request, entry, parent).values_list("pk", flat=True) if pk in locked]
    by_key = {str(pk): pk for pk in shown}
    named = [by_key[key] for key in wanted if key in by_key]
    taken = set(named)
    order = named + [pk for pk in shown if pk not in taken]
    field = entry.model._meta.get_field(entry.order_field)
    renumbered = []
    for position, pk in enumerate(order, start=1):
        row, number = locked[pk], field.to_python(position)
        if getattr(row, field.attname) != number:
            setattr(row, field.attname, number)
            renumbered.append(row)
    if any(not related_admin.has_change_permission(request, row) for row in renumbered):
        raise PermissionDenied
    for row in renumbered:
        row.save(update_fields=[field.name])
    moved = moved_rows(shown, order)
    return [locked[pk] for pk in order if pk in moved]


def moved_rows(before: list[Any], after: list[Any]) -> set[Any]:
    """The keys that moved among the others: all but a longest run of rows that kept their order (one row dragged to
    the top moved; the rows it passed only made room)."""
    place = {key: index for index, key in enumerate(before)}
    tails: list[int] = []  # the smallest last place of a run of each length
    ends: list[int] = []  # where in `after` that run ends
    previous: list[int | None] = []
    for index, key in enumerate(after):
        at = bisect.bisect_left(tails, place[key])
        previous.append(ends[at - 1] if at else None)
        if at == len(tails):
            tails.append(place[key])
            ends.append(index)
        else:
            tails[at], ends[at] = place[key], index
    kept, step = set(), ends[-1] if ends else None
    while step is not None:
        kept.add(after[step])
        step = previous[step]
    return set(after) - kept


def shown_keys(related_admin: Any, request: HttpRequest, entry: RelatedList, parent: Any) -> list[str]:
    return [str(pk) for pk in rows(related_admin, request, entry, parent).values_list("pk", flat=True)]


def moved_message(entry: RelatedList, moved: list[Any]) -> list[dict[str, Any]]:
    """Django's change message for the rows that moved (as an inline's edit writes it): the history says "Changed
    Position for collection item “…”.", the audit trail names each one."""
    label = capfirst(str(entry.model._meta.get_field(entry.order_field).verbose_name))
    name = str(entry.model._meta.verbose_name)
    return [{"changed": {"name": name, "object": str(row), "fields": [label]}} for row in moved]


# --- Add: the new row goes last -------------------------------------------------------------------------------------


def ordered_by(admin_site: Any, model: Any, fk_name: str) -> str:
    """The order field of an ordered list on this site that holds `model`'s rows by their foreign key `fk_name`;
    "" when there is none."""
    for model_admin in list(admin_site._registry.values()):
        try:
            entries = related_lists(model_admin)
        except FieldDoesNotExist:  # its own mistake: manage.py check says so (E301)
            continue
        for entry in entries:
            if entry.order_field and entry.model is model and entry.fk.name == fk_name:
                return entry.order_field
    return ""


def place_last(obj: Any, fk_name: str, order_field: str) -> None:
    """A new row's number: the next whole number after its record's rows (locked until the save), so it goes last."""
    model = type(obj)
    fk, field = model._meta.get_field(fk_name), model._meta.get_field(order_field)
    parent = getattr(obj, fk.attname)
    if parent is None:
        return
    numbers = model._default_manager.select_for_update().filter(**{fk.attname: parent})
    top = max((number for number in numbers.values_list(field.attname, flat=True) if number is not None), default=0)
    setattr(obj, field.attname, field.to_python(int(top) + 1))


def linked_already(model: Any, fk_name: str, value: Any) -> dict[str, Any]:
    """For a link row added with its record locked (`fk_name` = `value`): each other foreign key that the record may
    have once only (a unique constraint or unique_together of the two) with the values the record has already, to
    leave out of its choices: a station already in the group isn't offered again. {field name: lookups to exclude}."""
    found = {}
    for pair in _unique_pairs(model):
        if fk_name not in pair:
            continue
        (other,) = pair - {fk_name}
        field = model._meta.get_field(other)
        if isinstance(field, models.ForeignKey):
            used = model._default_manager.filter(**{fk_name: value}).values(field.attname)
            found[other] = {f"{field.target_field.attname}__in": used}
    return found


def _unique_pairs(model: Any) -> list[set[str]]:
    together = [set(names) for names in model._meta.unique_together]
    constrained = [set(constraint.fields) for constraint in model._meta.total_unique_constraints]
    return [names for names in together + constrained if len(names) == 2]


def without_field(fieldsets: Any, name: str) -> list[Any]:
    """The fieldsets without one field (also from a line of several)."""

    def kept(fields: Any) -> list[Any]:
        found = []
        for item in fields:
            if isinstance(item, list | tuple):
                line = [each for each in item if each != name]
                if line:
                    found.append(tuple(line))
            elif item != name:
                found.append(item)
        return found

    return [(title, {**options, "fields": kept(options.get("fields", ()))}) for title, options in fieldsets]


# --- Remove ---------------------------------------------------------------------------------------------------------


class RemoveForm(forms.Form):
    """The rows to remove: keys of this record's rows the related admin's queryset shows."""

    rows = forms.ModelMultipleChoiceField(queryset=None)

    def __init__(self, *args: Any, queryset: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["rows"].queryset = queryset


def blockers(related_admin: Any, request: HttpRequest, chosen: list[Any]) -> list[str]:
    """Why the chosen rows can't go, as the related admin's delete confirmation says it: records that go with them
    and this person may not delete, or records that still need them. Empty when nothing stops it."""
    _deleted, _counts, perms_needed, protected = related_admin.get_deleted_objects(chosen, request)
    if perms_needed:
        return [_("Other records go with them that you may not delete: %(names)s.")
                % {"names": ", ".join(sorted(str(name) for name in perms_needed))}]  # fmt: skip
    if protected:
        names = [str(item) for item in list(protected)[:5]]
        more = " …" if len(protected) > 5 else ""
        return [_("Other records still use them; remove those first: %(names)s.") % {"names": ", ".join(names) + more}]
    return []


def remove(related_admin: Any, request: HttpRequest, entry: RelatedList, parent: Any, chosen: list[Any]) -> None:
    """Deletes the chosen rows of this record as the related admin's "Delete selected" does (its history, audit trail
    and own `delete_queryset`), in the caller's transaction."""
    queryset = entry.model._default_manager.filter(pk__in=[row.pk for row in chosen], **{entry.fk.name: parent})
    related_admin.log_deletions(request, queryset)
    related_admin.delete_queryset(request, queryset)


# --- System checks ----------------------------------------------------------------------------------------------------


def check(model_admin: Any) -> list[checks.CheckMessage]:
    """admin_portal.E301: an entry names no reverse relation of the model; E302: its `order_field` is no number field
    of the related model, or the relation isn't a foreign key to the record."""
    problems: list[checks.CheckMessage] = []
    model, where = model_admin.model, type(model_admin)
    for entry in getattr(model_admin, "ui_related", ()) or ():
        accessor, options = (entry, {}) if isinstance(entry, str) else entry
        try:
            relation = reverse_relation(model, accessor)
        except FieldDoesNotExist:
            problems.append(checks.Error(
                f"ui_related names {accessor!r}, which is no reverse relation of {model._meta.label}.",
                hint="Use the related manager's name, e.g. the foreign key's related_name.",
                obj=where, id="admin_portal.E301",
            ))  # fmt: skip
            continue
        name = (options or {}).get("order_field")
        if name and not _number_field(relation, name):
            problems.append(checks.Error(
                f"ui_related {accessor!r}: order_field {name!r} is no integer, float or decimal field of "
                f"{relation.related_model._meta.label} that points at {model._meta.label} by a foreign key.",
                obj=where, id="admin_portal.E302",
            ))  # fmt: skip
    return problems


def _number_field(relation: Any, name: str) -> bool:
    if not relation.one_to_many:
        return False
    try:
        found = relation.related_model._meta.get_field(name)
    except FieldDoesNotExist:
        return False
    return bool(found.concrete) and isinstance(found, NUMBERS)
