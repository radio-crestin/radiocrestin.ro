"""The record picker (README.md "Record picker"): search, filter chips with counts, a
table of the first 50 with "select all shown", each name a quick look
(Ctrl/⌘ or the middle button: the record's page in a new tab), "First 50
of N. Search to narrow.". Ticked records are `<name>` values of the form
around it; ticked ones the filters hide stay ticked (hidden inputs). The
table redraws by itself (htmx), the page answers that request with
`respond()`.

What it picks comes from the app that owns the records (its own
picker function): the queryset, what the search looks in, the filters,
the columns and each row.

    picker = item_picker(request, others(request, group), url=dialog_url, name="pick")
    if (part := picker.respond()) is not None:
        return part
    context["picker"] = picker.context()

    {% component "ui/components/record_picker.html" with picker=picker %}{% endcomponent %}

The picker sends `ui-picked` (detail: {count}) when the ticked count changes.

The UI gallery shows the picker an app offers as its sample
(`provide_sample`, from its `ready`); without one it shows none.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from django.db.models import Count, Q
from django.template.response import TemplateResponse

from superapp.apps.admin_portal.ui.numbers import plain_number

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.db.models import QuerySet
    from django.http import HttpRequest

PICKER_VAR = "ui_picker"
SHOWN = 50
CHIPS = 6  # chips per filter; the others in its "More" selector


@dataclass(frozen=True)
class Filter:
    """A row of chips: `key` (the request's `<id>_<key>`), its label, the
    field filtered on (`site_id`), the field its chips are named by
    (`site__name`), and how a stored value reads (choices) or what a row
    without one is called."""

    key: str
    label: Any
    field: str
    names: str
    label_of: Callable[[Any], Any] | None = None
    none_label: Any = ""


@dataclass(frozen=True)
class Row:
    """One record in the table: its name (mono, a quick look), the line
    under it, the other columns' cells (safe HTML; the quick look shows
    them too), its page, and the quick look's second line."""

    pk: str
    name: str
    sub: str
    cells: list[Any]
    url: str
    line: str = ""


@dataclass(frozen=True)
class Kind:
    """What is picked, in words: the column of names, the other columns,
    the search's label and placeholder, the empty table, the quick look's link."""

    name_column: Any
    columns: tuple[Any, ...]
    search_label: Any
    placeholder: Any
    no_match: Any
    open_page: Any


@dataclass
class RecordPicker:
    request: HttpRequest
    queryset: QuerySet[Any]  # the rows this person may pick
    url: str  # answers the picker's own requests (respond())
    kind: Kind
    row: Callable[[Any], Row]
    search: tuple[str, ...] = ()  # lookups the search looks in (icontains)
    filters: tuple[Filter, ...] = ()
    related: tuple[str, ...] = ()  # select_related for the rows
    order: str = "name"
    name: str = "pick"
    id: str = "cpick"
    picked: list[str] = field(default_factory=list)

    def _data(self) -> Any:
        return self.request.POST if self.request.method == "POST" else self.request.GET

    def _values(self, key: str) -> list[str]:
        return [v for v in self._data().getlist(f"{self.id}_{key}") if v]

    def _query(self) -> str:
        return (self._data().get(f"{self.id}_q") or "").strip()

    def _ticked(self) -> list[str]:
        picked = self._data().getlist(self.name)
        return [v for v in picked if plain_number(v) is not None] or list(self.picked)

    def respond(self) -> TemplateResponse | None:
        """The picker's own request (search, a chip): only its body."""
        if self.request.GET.get(PICKER_VAR) != self.id:
            return None
        return TemplateResponse(self.request, "ui/components/record_picker_body.html", {"picker": self.context()})

    def _chips(self, narrowed: Callable[[str], QuerySet[Any]], chosen: dict[str, list[str]]) -> list[dict[str, Any]]:
        chips = []
        for one in self.filters:
            counted = (
                narrowed(one.key).order_by().values(one.field, one.names)
                .annotate(n=Count("pk")).order_by(one.names)
            )  # fmt: skip
            options = [
                {
                    "value": str(row[one.field]),
                    "label": str(one.label_of(row[one.names]) if one.label_of
                                 else row[one.names] or one.none_label),
                    "count": row["n"],
                    "on": str(row[one.field]) in chosen[one.key],
                }
                for row in counted
                if row[one.field] is not None
            ]  # fmt: skip
            if options:
                # The biggest few as chips (and every chosen one); the rest in a
                # searchable "More" selector that adds one as a chip.
                ranked = sorted(options, key=lambda o: (not o["on"], -o["count"]))
                top = sorted(ranked[:CHIPS], key=lambda o: o["label"].lower())
                chips.append({"key": one.key, "label": one.label, "options": top,
                              "rest": ranked[CHIPS:]})  # fmt: skip
        return chips

    def context(self) -> dict[str, Any]:
        base = self.queryset
        query = self._query()
        if query and self.search:
            match = Q()
            for lookup in self.search:
                # A dict first: Cython 3 crashes on a `**{...}` literal in a call.
                term = {f"{lookup}__icontains": query}
                match |= Q(**term)
            base = base.filter(match)
        chosen = {one.key: self._values(one.key) for one in self.filters}

        def narrowed(skip: str = "") -> QuerySet[Any]:
            found = base
            for one in self.filters:
                if one.key != skip and chosen[one.key]:
                    lookup = {f"{one.field}__in": chosen[one.key]}
                    found = found.filter(**lookup)
            return found

        found = narrowed().select_related(*self.related).order_by(self.order)
        total = found.count()
        ticked = self._ticked()
        rows = []
        for obj in found[:SHOWN]:
            row = self.row(obj)
            rows.append({"pk": row.pk, "name": row.name, "sub": row.sub, "cells": row.cells,
                         "url": row.url, "on": row.pk in ticked,
                         "peek": {"name": row.name, "line": row.line, "url": row.url}})  # fmt: skip
        shown = {row["pk"] for row in rows}
        return {
            "id": self.id, "name": self.name, "url": self.url, "q": query, "kind": self.kind,
            "chips": self._chips(narrowed, chosen), "rows": rows, "total": total,
            "more": total > SHOWN, "hidden": [pk for pk in ticked if pk not in shown],
            "all_on": bool(rows) and all(row["on"] for row in rows),
            "var": PICKER_VAR,
        }  # fmt: skip


# The gallery's sample: (request, url, id) -> a picker, from the app that offers one.
_SAMPLE: list[Callable[[HttpRequest, str, str], RecordPicker]] = []


def provide_sample(make: Callable[[HttpRequest, str, str], RecordPicker]) -> None:
    """An app's picker for the UI gallery (its `ready`); the last one wins."""
    _SAMPLE[:] = [make]


def sample(request: HttpRequest, url: str, id: str) -> RecordPicker | None:
    """The gallery's sample picker, or None when no app offers one."""
    return _SAMPLE[0](request, url, id) if _SAMPLE else None
