"""The Filter popover's fields and the pills of what is applied (themes/base/templates/ui/list/filter.html, pills.html).

`fields(cl)` describes each list filter for the popover: its kind (the theme's filters: date, number, choice, boolean,
related, text; any other filter whose choices are links: "links", a radio list of Django's own links; one that draws
its own inputs, as unfold.contrib's: "form", its own template inside the popover), whether it is applied, the pill's
words and the link that removes it. `pills(cl)` adds the lookups no filter covers (a "View all" link's
`?customer__id__exact=12`: ui/lookup_chips.py). Nothing here filters: the ChangeList already did.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl, urlencode

from django.contrib.admin.views.main import PAGE_VAR
from django.urls import NoReverseMatch, reverse
from django.utils.text import capfirst

from superapp.apps.admin_portal.components.inputs.date_range_picker import date_range_picker

from .fields import OPERATORS, UIFieldFilter

LOOK_VAR = "look"


@dataclass
class FilterField:
    key: str
    title: str
    kind: str
    active: bool
    value: str
    remove: str
    expected: list[str]
    state: dict[str, Any] = field(default_factory=dict)
    operators: list[tuple[str, Any]] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)
    links: list[dict[str, Any]] = field(default_factory=list)
    html: str = ""
    picker: Any = None
    search_url: str = ""
    fixed: bool = False


def _plain(query: str) -> str:
    """A query string without the page and the quick look (a filter starts at the first page)."""
    pairs = [(k, v) for k, v in parse_qsl(query.lstrip("?"), keep_blank_values=True) if k not in (PAGE_VAR, LOOK_VAR)]
    return f"?{urlencode(pairs)}"


def _search_url(cl: Any, spec: UIFieldFilter) -> str:
    """The related admin's autocomplete (Django's own view: its search_fields, queryset and view permission)."""
    opts = spec.field.model._meta
    try:
        base = reverse(f"{cl.model_admin.admin_site.name}:autocomplete")
    except NoReverseMatch:
        return ""
    return f"{base}?{urlencode({'app_label': opts.app_label, 'model_name': opts.model_name, 'field_name': spec.field.name})}"


def _ours(cl: Any, spec: UIFieldFilter, found: FilterField) -> None:
    found.kind = spec.ui_kind
    found.state = spec.ui_state()
    found.operators = [(key, str(label)) for key, label in OPERATORS.get(spec.ui_kind, [])]
    found.names = {suffix: spec.name(suffix) for suffix in spec.suffixes}
    if spec.ui_kind == "related":
        found.names["isnull"] = spec.isnull_name
        found.search_url = _search_url(cl, spec) if found.state.get("searchable") else ""
    if spec.ui_kind == "date":
        state = found.state
        found.picker = date_range_picker(
            f"_{found.key}_start", f"_{found.key}_end",
            *(spec.range() if state["op"] == "between" else (None, None)),
            presets=(), months=1, inline=True,
        )  # fmt: skip


def _theirs(cl: Any, spec: Any, found: FilterField) -> None:
    """A filter of Django, Unfold or the project: its links as a radio list, else its own inputs."""
    from django.contrib.admin.templatetags.admin_list import admin_list_filter  # noqa: PLC0415

    remove = _plain(found.remove)
    links = []
    for choice in spec.choices(cl):
        if not isinstance(choice, dict) or not choice.get("query_string"):
            continue
        href = _plain(str(choice["query_string"]))
        if href == remove:
            continue  # "All": the pill's ⊗ does that
        links.append({"label": str(choice.get("display")), "href": href, "selected": bool(choice.get("selected")) and found.active})
    if links:
        found.kind = "links"
        found.links = links
        found.value = ", ".join(link["label"] for link in links if link["selected"])
    else:
        found.kind = "form"
        found.html = admin_list_filter(cl, spec)
    if found.active and not found.value:
        found.value = ", ".join(str(v) for name in found.expected for v in _list(cl.params.get(name)) if v)


def _list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list | tuple) else [value]


def fields(cl: Any) -> list[FilterField]:
    """Every list filter the person can use, in list_filter's order."""
    found = []
    for index, spec in enumerate(cl.filter_specs):
        if not spec.has_output():
            continue
        names = [str(name) for name in spec.expected_parameters() if name]
        active = spec.is_active() if isinstance(spec, UIFieldFilter) else any(name in cl.params for name in names)
        item = FilterField(
            key=f"f{index}",
            title=capfirst(str(spec.title)),
            kind="",
            active=active,
            value=spec.ui_value() if isinstance(spec, UIFieldFilter) else "",
            remove=cl.get_query_string(remove=[*names, PAGE_VAR, LOOK_VAR]),
            expected=names,
        )
        if isinstance(spec, UIFieldFilter):
            _ours(cl, spec, item)
        else:
            _theirs(cl, spec, item)
        found.append(item)
    return found


def pills(cl: Any, filter_fields: list[FilterField]) -> list[FilterField]:
    """What is applied, as pills: the lookups no filter covers first (only their ⊗), then the filters."""
    from superapp.apps.admin_portal.ui import lookup_chips  # noqa: PLC0415

    fixed = [
        FilterField(key=f"x{index}", title=chip["title"], kind="fixed", active=True, value=chip["value"],
                    remove=chip["remove"], expected=[], fixed=True)
        for index, chip in enumerate(lookup_chips.chips(cl, cl.ui_extra_lookups))
    ]  # fmt: skip
    return [*fixed, *(item for item in filter_fields if item.active)]
