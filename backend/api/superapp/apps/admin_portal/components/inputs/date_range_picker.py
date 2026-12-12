"""The date range control (Stripe's "Date range | Last 7 days ▾"): a chip that opens a popover with a column of
periods, Start and End fields you can type in, two months with a preview of the range under the pointer, Clear and
Apply. Nothing changes until Apply; the dates go out as ISO dates (2026-12-05) in two fields of the page's form, so a
GET form puts them in the query string. Open it when a page filters by a period: a list's date filter, a dashboard's
toolbar, a report.

In a view (a GET form, a toolbar) build it and include the template:

    picker = date_range_picker("start", "end", *read_range(request.GET, "start", "end"),
                               presets=("today", "last_7_days", "last_4_weeks", "month_to_date", "all_time"))
    {% include "components/inputs/date_range_picker.html" with picker=picker %}

In a Django form, the field cleans to (start, end) or None:

    period = DateRangePickerField(required=False, presets=("last_7_days", "month_to_date"), names=("after", "before"))
    # posted as period_after / period_before; chip_label= names the chip ("Date range")

Options: `presets` (keys of PRESETS, or (key, label) pairs; () for none), `label` (the chip's words), `months` (1 or
2), `inline` (only the panel, no chip, popover or footer: every change goes straight into the fields; for a filter
popover that has its own Apply), `allow_future` (days after today can be picked), `submit` (Apply submits the form
around it: a GET form, or one with hx-get). Apply also fires `change` on both fields and a `date-range-apply` event
(detail: start, end, preset) on the control. The periods are worked out here, in the site's time zone; the browser
only copies them.
"""

from __future__ import annotations

import datetime as dt
import itertools
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from django import forms
from django.utils import formats, timezone, translation
from django.utils.translation import gettext_lazy as _

from .date_range import DateRangeField, months_before

_ids = itertools.count(1)


def _quarter_start(today: dt.date) -> dt.date:
    return today.replace(month=(today.month - 1) // 3 * 3 + 1, day=1)


def _last_month(today: dt.date) -> tuple[dt.date, dt.date]:
    end = today.replace(day=1) - dt.timedelta(days=1)
    return end.replace(day=1), end


RANGES: Final[dict[str, Callable[[dt.date], tuple[dt.date | None, dt.date | None]]]] = {
    "today": lambda today: (today, today),
    "yesterday": lambda today: (today - dt.timedelta(days=1), today - dt.timedelta(days=1)),
    "last_7_days": lambda today: (today - dt.timedelta(days=6), today),
    "last_30_days": lambda today: (today - dt.timedelta(days=29), today),
    "last_4_weeks": lambda today: (today - dt.timedelta(days=27), today),
    "last_3_months": lambda today: (months_before(today, 3) + dt.timedelta(days=1), today),
    "last_6_months": lambda today: (months_before(today, 6) + dt.timedelta(days=1), today),
    "last_12_months": lambda today: (months_before(today, 12) + dt.timedelta(days=1), today),
    "month_to_date": lambda today: (today.replace(day=1), today),
    "quarter_to_date": lambda today: (_quarter_start(today), today),
    "year_to_date": lambda today: (today.replace(month=1, day=1), today),
    "last_month": _last_month,
    "all_time": lambda today: (None, None),
}
PRESETS: Final = {
    "today": _("Today"),
    "yesterday": _("Yesterday"),
    "last_7_days": _("Last 7 days"),
    "last_30_days": _("Last 30 days"),
    "last_4_weeks": _("Last 4 weeks"),
    "last_3_months": _("Last 3 months"),
    "last_6_months": _("Last 6 months"),
    "last_12_months": _("Last 12 months"),
    "month_to_date": _("Month to date"),
    "quarter_to_date": _("Quarter to date"),
    "year_to_date": _("Year to date"),
    "last_month": _("Last month"),
    "all_time": _("All time"),
}
# Stripe's Home list.
DEFAULT_PRESETS: Final = (
    "today", "last_7_days", "last_4_weeks", "last_6_months", "month_to_date", "quarter_to_date", "all_time",
)  # fmt: skip
PresetSpec = str | tuple[str, Any]


@dataclass(frozen=True)
class Period:
    """One period of the presets column, its dates worked out for today."""

    key: str
    label: str
    start: dt.date | None
    end: dt.date | None

    @property
    def start_iso(self) -> str:
        return self.start.isoformat() if self.start else ""

    @property
    def end_iso(self) -> str:
        return self.end.isoformat() if self.end else ""


def periods(specs: Iterable[PresetSpec], today: dt.date | None = None) -> list[Period]:
    """The periods for these keys (or (key, label) pairs: "month_to_date" as "Current month"), unknown keys left out."""
    today = today or timezone.localdate()
    found = []
    for spec in specs:
        key, label = (spec, None) if isinstance(spec, str) else (spec[0], spec[1])
        if key in RANGES:
            found.append(Period(key, str(label or PRESETS[key]), *RANGES[key](today)))
    return found


def parse_date(value: Any) -> dt.date | None:
    """An ISO date from a query string or a post, else None (never an error)."""
    try:
        return dt.date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def read_range(params: Mapping[str, Any], start_name: str, end_name: str) -> tuple[dt.date | None, dt.date | None]:
    """The two dates of a query string (request.GET), None where one is missing or isn't a date; a reversed pair is
    put the right way round."""
    start, end = parse_date(params.get(start_name)), parse_date(params.get(end_name))
    if start and end and end < start:
        start, end = end, start
    return start, end


def day_label(day: dt.date, today: dt.date | None = None) -> str:
    """A day as the language writes it, the year only when it isn't this one (DESIGN_SYSTEM.md §16: "5 Dec",
    "5 Dec 2025", German "05.12.")."""
    from superapp.apps.admin_portal.ui.table import short_text  # noqa: PLC0415

    return short_text(day, today)


def range_label(start: dt.date | None, end: dt.date | None, today: dt.date | None = None) -> str:
    """"1 Dec → 8 Dec", one day alone, "From 1 Dec", "Until 8 Dec" (with the year when it isn't this one), or ""."""
    if start and end:
        return day_label(start, today) if start == end else f"{day_label(start, today)} → {day_label(end, today)}"
    if start:
        return str(_("From %(day)s") % {"day": day_label(start, today)})
    if end:
        return str(_("Until %(day)s") % {"day": day_label(end, today)})
    return ""


@dataclass
class DateRangePicker:
    """What the template draws (date_range_picker() builds it)."""

    start_name: str
    end_name: str
    start: dt.date | None
    end: dt.date | None
    label: str
    periods: list[Period]
    empty_label: str
    months: int = 2
    inline: bool = False
    allow_future: bool = False
    submit: bool = False
    today: dt.date = field(default_factory=timezone.localdate)
    id: str = field(default_factory=lambda: f"ui-drp-{next(_ids)}")
    attrs: dict[str, Any] = field(default_factory=dict)

    @property
    def start_iso(self) -> str:
        return self.start.isoformat() if self.start else ""

    @property
    def end_iso(self) -> str:
        return self.end.isoformat() if self.end else ""

    @property
    def period(self) -> Period | None:
        """The period the dates are, if one of the column's is ("Last 7 days")."""
        return next((p for p in self.periods if (p.start, p.end) == (self.start, self.end)), None)

    @property
    def value_label(self) -> str:
        """The chip's value: the period's name, else the dates, else `empty_label`."""
        period = self.period
        return period.label if period else range_label(self.start, self.end, self.today) or self.empty_label

    @property
    def max_iso(self) -> str:
        return "" if self.allow_future else self.today.isoformat()

    @property
    def week_start(self) -> int:
        return int(formats.get_format("FIRST_DAY_OF_WEEK") or 0)

    @property
    def date_format(self) -> str:
        """The language's DATE_FORMAT ("j M Y"): the browser writes an applied range the way the server does."""
        return str(formats.get_format("DATE_FORMAT"))

    @property
    def date_format_this_year(self) -> str:
        """DATE_FORMAT without the year ("j M"), for a day of this year (range_label)."""
        from superapp.apps.admin_portal.ui.table import YEAR  # noqa: PLC0415

        return YEAR.sub("", self.date_format)

    @property
    def lang(self) -> str:
        return translation.get_language() or "en"


def date_range_picker(  # noqa: PLR0913 - keyword options of one control
    start_name: str = "start",
    end_name: str = "end",
    start: dt.date | None = None,
    end: dt.date | None = None,
    *,
    presets: Iterable[PresetSpec] = DEFAULT_PRESETS,
    label: Any = None,
    empty_label: Any = None,
    months: int = 2,
    inline: bool = False,
    allow_future: bool = False,
    submit: bool = False,
    today: dt.date | None = None,
    attrs: dict[str, Any] | None = None,
) -> DateRangePicker:
    """The control for two fields named `start_name` and `end_name` (the module's docstring)."""
    today = today or timezone.localdate()
    return DateRangePicker(
        start_name=start_name,
        end_name=end_name,
        start=start,
        end=end,
        label=str(label if label is not None else _("Date range")),
        periods=periods(presets, today),
        empty_label=str(empty_label if empty_label is not None else _("All time")),
        months=2 if months >= 2 else 1,  # noqa: PLR2004
        inline=inline,
        allow_future=allow_future,
        submit=submit,
        today=today,
        attrs=dict(attrs or {}),
    )


class DateRangePickerWidget(forms.MultiWidget):
    """Two hidden fields (`<name>_<suffix>`) under the chip and its popover."""

    template_name = "components/inputs/date_range_picker_widget.html"

    def __init__(  # noqa: PLR0913 - the control's options
        self,
        attrs: dict[str, Any] | None = None,
        *,
        names: tuple[str, str] = ("0", "1"),
        presets: Iterable[PresetSpec] = DEFAULT_PRESETS,
        label: Any = None,
        months: int = 2,
        inline: bool = False,
        allow_future: bool = False,
        submit: bool = False,
    ) -> None:
        self.presets = tuple(presets)
        self.label, self.months, self.inline = label, months, inline
        self.allow_future, self.submit = allow_future, submit
        super().__init__({names[0]: forms.HiddenInput(), names[1]: forms.HiddenInput()}, attrs)

    def decompress(self, value: Any) -> list[Any]:
        if isinstance(value, tuple | list) and len(value) == 2:  # noqa: PLR2004 - (start, end)
            return list(value)
        return [None, None]

    def get_context(self, name: str, value: Any, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = super().get_context(name, value, attrs)
        start_widget, end_widget = context["widget"]["subwidgets"]
        context["widget"]["picker"] = date_range_picker(
            start_widget["name"],
            end_widget["name"],
            parse_date(start_widget["value"]),
            parse_date(end_widget["value"]),
            presets=self.presets,
            label=self.label,
            months=self.months,
            inline=self.inline,
            allow_future=self.allow_future,
            submit=self.submit,
            attrs={k: v for k, v in (context["widget"]["attrs"] or {}).items() if k != "id"},
        )
        return context

    def value_from_datadict(self, data: Any, files: Any, name: str) -> list[Any]:
        return [parse_date(value) for value in super().value_from_datadict(data, files, name)]


class DateRangePickerField(DateRangeField):
    """(start, end) or None, as DateRangeField; drawn by DateRangePickerWidget."""

    def __init__(self, *, names: tuple[str, str] = ("0", "1"), chip_label: Any = None, **kwargs: Any) -> None:
        options = {k: kwargs.pop(k) for k in ("months", "inline", "allow_future", "submit") if k in kwargs}
        presets = kwargs.pop("presets", DEFAULT_PRESETS)
        kwargs.setdefault("widget", DateRangePickerWidget(names=names, presets=presets, label=chip_label, **options))
        super().__init__(presets=False, **kwargs)
