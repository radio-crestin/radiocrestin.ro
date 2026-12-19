"""A date range: two dates side by side and, beside them, a menu of the usual periods (Today, Last 7 days, Last 4
weeks, Last 3 months, Month to date, Year to date, All time) that fills both.

    period = DateRangeField(required=False)                   # cleaned: (date(2026, 1, 1), date(2026, 1, 31)) or None
    period = DateRangeField(widget=DateRangeWidget(presets=("today", "last_7_days", "month_to_date")))

The periods are worked out on the server, in the site's time zone, and written on the menu's items: the browser
only copies them into the fields. Without JavaScript the two dates work on their own and the menu stays hidden.
"All time" empties both (the field must not be required for it to clean to None).
"""

from __future__ import annotations

import calendar
import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Final

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .date import DateInput

PRESETS: Final = ("today", "last_7_days", "last_4_weeks", "last_3_months", "month_to_date", "year_to_date", "all_time")
LABELS: Final = {
    "today": _("Today"),
    "last_7_days": _("Last 7 days"),
    "last_4_weeks": _("Last 4 weeks"),
    "last_3_months": _("Last 3 months"),
    "month_to_date": _("Month to date"),
    "year_to_date": _("Year to date"),
    "all_time": _("All time"),
}


@dataclass(frozen=True)
class Preset:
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


def months_before(day: dt.date, months: int) -> dt.date:
    """The same day `months` earlier (the month's last day when that month is shorter: 31 May -> 28 Feb)."""
    index = day.year * 12 + day.month - 1 - months
    year, month = divmod(index, 12)
    return day.replace(year=year, month=month + 1, day=min(day.day, calendar.monthrange(year, month + 1)[1]))


def preset_range(key: str, today: dt.date) -> tuple[dt.date | None, dt.date | None]:
    """The first and last day of a period ending today (inclusive)."""
    ranges = {
        "today": (today, today),
        "last_7_days": (today - dt.timedelta(days=6), today),
        "last_4_weeks": (today - dt.timedelta(days=27), today),
        "last_3_months": (months_before(today, 3) + dt.timedelta(days=1), today),
        "month_to_date": (today.replace(day=1), today),
        "year_to_date": (today.replace(month=1, day=1), today),
        "all_time": (None, None),
    }
    return ranges[key]


def presets_for(keys: Iterable[str], today: dt.date | None = None) -> list[Preset]:
    today = today or timezone.localdate()
    return [Preset(key, str(LABELS[key]), *preset_range(key, today)) for key in keys if key in LABELS]


class DateRangeWidget(forms.MultiWidget):
    template_name = "components/inputs/date_range.html"

    def __init__(self, attrs: dict[str, Any] | None = None, *, presets: bool | Iterable[str] = True) -> None:
        self.presets = PRESETS if presets is True else tuple(presets or ())
        start = DateInput(attrs={"aria-label": _("Start date")})
        end = DateInput(attrs={"aria-label": _("End date")})
        super().__init__([start, end], attrs)  # posted as <name>_0 and <name>_1, as Django's own

    def decompress(self, value: Any) -> list[Any]:
        if isinstance(value, tuple | list) and len(value) == 2:  # noqa: PLR2004 - (start, end)
            return list(value)
        return [None, None]

    def get_context(self, name: str, value: Any, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = super().get_context(name, value, attrs)
        context["widget"]["presets"] = presets_for(self.presets)
        return context


class DateRangeField(forms.MultiValueField):
    widget = DateRangeWidget
    default_error_messages = {
        "incomplete": _("Enter both dates, or neither."),
        "order": _("The end date is before the start date."),
    }

    def __init__(self, *, presets: bool | Iterable[str] = True, **kwargs: Any) -> None:
        fields = (forms.DateField(), forms.DateField())
        kwargs.setdefault("widget", DateRangeWidget(presets=presets))
        super().__init__(fields, require_all_fields=False, **kwargs)

    def compress(self, data_list: list[Any]) -> tuple[dt.date, dt.date] | None:
        if not data_list or not any(data_list):
            return None
        start, end = (list(data_list) + [None, None])[:2]
        if not (start and end):
            raise ValidationError(self.error_messages["incomplete"], code="incomplete")
        if end < start:
            raise ValidationError(self.error_messages["order"], code="order")
        return start, end
