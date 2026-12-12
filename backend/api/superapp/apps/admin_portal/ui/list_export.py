"""The list's Export dialog, Stripe's (ui/data_exchange.py; DESIGN_SYSTEM.md §10 "Export"):

- **Time zone**: the project's ("Europe/Bucharest (UTC+02:00)", the default) or UTC; date-time columns are written in
  it and say so in their names ("created (UTC)", "created (Europe/Bucharest)"). A project on UTC has no choice.
- **Date range**: radios that say the dates they cover ("Last 7 days   5 Dec–11 Dec"), and Custom with
  the date range control, on the admin's `get_ui_export_date_field` (`ui_export_date_field`, else the first date
  field in list_filter, else `date_hierarchy`; none: no date range).
  The range is worked out on the server from the radio's key, on top of the list's search, filters and view.
- **Columns**: "Default (N)" (the list's visible columns), "All columns (M)" or "Custom", whose boxes are grouped by
  the admin's fieldsets, each group with its own "Select all".
- **CSV** is streamed (rows written as they are read, in chunks; no file held in memory), each cell guarded against
  formulas (exchange_formats.neutralise).
"""

from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from django.db import models
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from import_export.widgets import DateTimeWidget

from superapp.apps.admin_portal.components.inputs.date_range_picker import (
    date_range_picker,
    periods,
    read_range,
)
from superapp.apps.admin_portal.ui.exchange_formats import neutralise

if TYPE_CHECKING:
    from collections.abc import Iterator

    from django.http import HttpRequest

RANGE_FIELD = "ui_range"
ZONE_FIELD = "ui_tz"
START_FIELD, END_FIELD = "ui_range_start", "ui_range_end"
COLUMNS_FIELD = "ui_columns"
# Stripe's export ranges, in its order (keys of components/inputs/date_range_picker.py RANGES).
RANGE_PRESETS = (
    ("today", gettext_lazy("Today")),
    ("month_to_date", gettext_lazy("Current month")),
    ("last_7_days", gettext_lazy("Last 7 days")),
    ("last_4_weeks", gettext_lazy("Last 4 weeks")),
    ("last_month", gettext_lazy("Last month")),
)


@dataclass
class ZoneChoice:
    key: str  # "local" | "utc"
    label: str
    checked: bool = False


def project_zone() -> Any:
    return timezone.get_current_timezone()


def zone_name(zone: Any) -> str:
    return "UTC" if zone is dt.UTC else str(getattr(zone, "key", None) or zone)


def zone_choices(request: HttpRequest) -> list[ZoneChoice]:
    """The project's time zone ("Europe/Bucharest (UTC+02:00)", checked unless UTC was posted) and UTC; none when the
    project's zone is UTC itself."""
    zone = project_zone()
    offset = timezone.now().astimezone(zone).utcoffset() or dt.timedelta(0)
    if not offset and zone_name(zone) in ("UTC", "Etc/UTC", "GMT"):
        return []
    minutes = int(offset.total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    label = f"{zone_name(zone)} (UTC{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d})"
    utc = request.POST.get(ZONE_FIELD) == "utc"
    return [ZoneChoice("local", label, not utc), ZoneChoice("utc", "UTC", utc)]


def posted_zone(request: HttpRequest) -> Any:
    """The zone the export writes date-times in: UTC when asked for (or the project's is UTC), else the project's."""
    return dt.UTC if request.POST.get(ZONE_FIELD) == "utc" or not zone_choices(request) else project_zone()


def short_range(start: dt.date, end: dt.date, today: dt.date) -> str:
    """Stripe's dates beside a range: "9 Dec", "1 Dec–9 Dec"; the year only when it isn't this one."""
    from django.utils import formats  # noqa: PLC0415

    from superapp.apps.admin_portal.ui.table import YEAR  # noqa: PLC0415

    full = formats.get_format("DATE_FORMAT")

    def day(value: dt.date) -> str:
        return formats.date_format(value, YEAR.sub("", full) if value.year == today.year else full)

    return day(start) if start == end else f"{day(start)}–{day(end)}"


@dataclass
class RangeChoice:
    key: str
    label: str
    dates: str = ""
    checked: bool = False


@dataclass
class ColumnGroup:
    title: str
    boxes: list[Any] = field(default_factory=list)


def date_field(admin: Any, request: HttpRequest) -> str:
    """The field an export's date range applies to ("" for none): the admin's `get_ui_export_date_field` (an admin
    without the theme's list: its `date_hierarchy`), when it names a date or date-time field of the model."""
    getter = getattr(admin, "get_ui_export_date_field", None)
    name = getter(request) if getter else admin.date_hierarchy
    if not name:
        return ""
    try:
        model_field = admin.model._meta.get_field(str(name))
    except Exception:  # noqa: BLE001 - a typo in the admin's option: no date range rather than an error
        return ""
    return str(name) if isinstance(model_field, models.DateField) else ""


def range_choices(request: HttpRequest, today: dt.date | None = None) -> list[RangeChoice]:
    """The date range radios, each with the dates it covers; the posted one (else "All") checked."""
    today = today or timezone.localdate()
    wanted = str(request.POST.get(RANGE_FIELD) or "all")
    found = [RangeChoice(p.key, p.label, short_range(p.start, p.end, today)) for p in periods(RANGE_PRESETS, today)]
    found += [RangeChoice("all", _("All")), RangeChoice("custom", _("Custom"))]
    for choice in found:
        choice.checked = choice.key == wanted
    if not any(choice.checked for choice in found):
        found[-2].checked = True
    return found


def custom_picker(request: HttpRequest) -> Any:
    start, end = read_range(request.POST, START_FIELD, END_FIELD)
    return date_range_picker(START_FIELD, END_FIELD, start, end, presets=(), months=1, inline=True)


def posted_range(request: HttpRequest, today: dt.date | None = None) -> tuple[dt.date | None, dt.date | None]:
    """The dates the posted radio covers, worked out here (never dates sent for a preset); (None, None): all."""
    key = str(request.POST.get(RANGE_FIELD) or "all")
    if key == "custom":
        return read_range(request.POST, START_FIELD, END_FIELD)
    found = periods([key], today or timezone.localdate()) if key in dict(RANGE_PRESETS) else []
    return (found[0].start, found[0].end) if found else (None, None)


def within_range(admin: Any, request: HttpRequest, queryset: models.QuerySet[Any]) -> models.QuerySet[Any]:
    """The rows whose date field falls in the posted range (days in the current time zone)."""
    name = date_field(admin, request)
    start, end = posted_range(request)
    if not name or not (start or end):
        return queryset
    lookup = f"{name}__date" if isinstance(admin.model._meta.get_field(name), models.DateTimeField) else name
    if start:
        queryset = queryset.filter(**{f"{lookup}__gte": start})
    if end:
        queryset = queryset.filter(**{f"{lookup}__lte": end})
    return queryset


def column_groups(admin: Any, request: HttpRequest, form: Any) -> list[ColumnGroup]:
    """The export's boxes grouped by the admin's fieldsets (a field in none: "Other"), in the resource's order."""
    resources = {resource.__name__: resource for resource in getattr(form, "resources", ())}
    fieldsets = admin.get_fieldsets(request)
    where: dict[str, str] = {}
    for title, options in fieldsets:
        for line in options.get("fields", ()):
            for name in line if isinstance(line, (list, tuple)) else (line,):
                where.setdefault(str(name), str(title or _("Details")))
    groups: dict[str, ColumnGroup] = {}
    many = len(resources) > 1
    for bound in form:
        if not getattr(bound.field, "is_selectable_field", False):
            continue
        resource = resources.get(bound.field.resource_name)
        name = bound.name.removeprefix(f"{bound.field.resource_name.lower()}_")
        attribute = name
        if resource is not None:
            column = resource.fields.get(name) if hasattr(resource, "fields") else None
            attribute = str(getattr(column, "attribute", None) or name)
        title = where.get(attribute.split("__")[0], _("Other"))
        if many and resource is not None:
            title = f"{resource.get_display_name()} · {title}"
        groups.setdefault(title, ColumnGroup(title)).boxes.append(bound)
    other = [group for key, group in groups.items() if key.endswith(str(_("Other")))]
    return [group for group in groups.values() if group not in other] + other


# ------------------------------------------------------------------------------------- date-times in one time zone
def datetime_columns(resource: Any, export_fields: Any) -> list[bool]:
    """Which of the export's columns hold date-times (written in the chosen time zone)."""
    columns = resource.get_export_fields(export_fields)
    return [isinstance(getattr(column, "widget", None), DateTimeWidget) for column in columns]


def zoned_headers(headers: list[str], marks: list[bool], zone: Any) -> list[str]:
    """A date-time column's name with its time zone: "created (UTC)"."""
    suffix = f" ({zone_name(zone)})"
    pairs = zip(headers, marks, strict=False)
    return [f"{name}{suffix}" if marked and not name.endswith(suffix) else name for name, marked in pairs]


def export_in_zone(resource: Any, queryset: Any, export_fields: Any, zone: Any = dt.UTC, **kwargs: Any) -> Any:
    """The library's export (a tablib Dataset), its date-times in `zone` and named so."""
    with timezone.override(zone):
        dataset = resource.export(queryset=queryset, export_fields=export_fields, **kwargs)
    dataset.headers = zoned_headers(list(dataset.headers or []), datetime_columns(resource, export_fields), zone)
    return dataset


# ------------------------------------------------------------------------------------------------ streamed CSV
def streams(resource: Any, file_format: Any) -> bool:
    """A CSV export of a resource that builds its rows the library's way (no `export` or `after_export` of its own,
    which would need the whole table) is streamed."""
    from import_export.resources import Resource  # noqa: PLC0415

    kind = type(resource)
    return (
        file_format.get_extension() == "csv"
        and not file_format.is_binary()
        and kind.export is Resource.export
        and kind.after_export is Resource.after_export
    )


class _Echo:
    def write(self, value: str) -> str:
        return value


def csv_rows(  # noqa: PLR0913 - the export's parts
    resource: Any, queryset: Any, export_fields: Any, encoding: str = "utf-8", zone: Any = dt.UTC, **kwargs: Any
) -> Iterator[bytes]:
    """A CSV file, row by row (StreamingHttpResponse): the headers, then each record, cells neutralised, in `zone` and
    the request's language (the generator runs after the view returned)."""
    language = translation.get_language()
    writer = csv.writer(_Echo())

    def rows() -> Iterator[bytes]:
        with translation.override(language), timezone.override(zone):
            resource.before_export(queryset, **kwargs)
            rows_qs = resource.filter_export(queryset, **kwargs)
            headers = resource.get_export_headers(selected_fields=export_fields)
            names = zoned_headers(headers, datetime_columns(resource, export_fields), zone)
            yield writer.writerow(names).encode(encoding)
            for obj in resource.iter_queryset(rows_qs):
                cells = resource.export_resource(obj, selected_fields=export_fields, **kwargs)
                yield writer.writerow([neutralise(cell) for cell in cells]).encode(encoding)

    return rows()
