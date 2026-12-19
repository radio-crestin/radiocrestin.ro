"""A dashboard's toolbar filters, read from the URL (?start=2026-12-05&end=2026-12-11&interval=day&compare=...): the
date range control ("Date range | Last 7 days ▾", components/inputs/date_range_picker.py: Start and End as ISO dates),
then the chips "Daily ▾" and "Compare | Previous period ▾" (filter_chip.html). Unknown or missing values fall back to
the defaults (the last 7 days, daily, against the previous period), so every URL shows something sensible."""

from __future__ import annotations

import datetime as dt
from typing import Any

from django import forms
from django.http import QueryDict
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from ...components.inputs.date_range_picker import DateRangePicker, date_range_picker, read_range
from . import periods
from .periods import Window
from .registry import dashboard_params

# The date range control's periods on a dashboard (Stripe's Home list, without "All time": a window has a start).
PRESETS = (
    "today", "last_7_days", "last_4_weeks", "last_3_months", "last_6_months", "month_to_date", "quarter_to_date",
    "year_to_date",
)  # fmt: skip
DEFAULT_DAYS = 7
LONGEST_DAYS = 3 * 366  # a longer range starts later: never thousands of buckets
INTERVALS = [
    (periods.HOUR, _("Hourly")),
    (periods.DAY, _("Daily")),
    (periods.WEEK, _("Weekly")),
    (periods.MONTH, _("Monthly")),
]
COMPARISONS = [
    (periods.PREVIOUS_PERIOD, _("Previous period")),
    (periods.PREVIOUS_YEAR, _("Previous year")),
    (periods.NO_COMPARISON, _("No comparison")),
]
DEFAULT_INTERVAL = periods.DAY
DEFAULT_COMPARE = periods.PREVIOUS_PERIOD
# The intervals a range of up to N days can be shown in: never one bucket only, never hundreds.
ALLOWED_INTERVALS = (
    (1, (periods.HOUR,)),
    (3, (periods.HOUR, periods.DAY)),
    (14, (periods.DAY,)),
    (62, (periods.DAY, periods.WEEK)),
    (186, (periods.DAY, periods.WEEK, periods.MONTH)),
    (LONGEST_DAYS, (periods.WEEK, periods.MONTH)),
)


def allowed_intervals(days: int) -> tuple[str, ...]:
    return next((allowed for most, allowed in ALLOWED_INTERVALS if days <= most), ALLOWED_INTERVALS[-1][1])


class DashboardFilters(forms.Form):
    """The toolbar's values in force: what the person chose where valid, the defaults elsewhere."""

    interval = forms.ChoiceField(label=_("Interval"), choices=INTERVALS, required=False)
    compare = forms.ChoiceField(label=_("Compare"), choices=COMPARISONS, required=False)

    def __init__(self, data: QueryDict | dict[str, Any] | None = None, *, page: str = "", **kwargs: Any) -> None:
        data = data or {}
        super().__init__({name: data.get(name) or "" for name in ("interval", "compare")}, **kwargs)
        self.first, self.last = self._days(*read_range(data, "start", "end"))
        # The page's own parameters (registry.register_dashboard_params), as given: the page checks them
        # (radiocrestin.ro, for upstream).
        self.extra = {name: str(data.get(name)) for name in dashboard_params(page) if data.get(name)}

    @staticmethod
    def _days(first: dt.date | None, last: dt.date | None) -> tuple[dt.date, dt.date]:
        today = timezone.localdate()
        last = last or today
        first = first or (last - dt.timedelta(days=DEFAULT_DAYS - 1))
        return max(first, last - dt.timedelta(days=LONGEST_DAYS - 1)), last

    @property
    def days(self) -> int:
        return (self.last - self.first).days + 1

    @property
    def values(self) -> dict[str, str]:
        """The filters in force, as the URL writes them."""
        self.is_valid()  # cleans: cleaned_data then holds the valid fields
        chosen = self.cleaned_data
        allowed = allowed_intervals(self.days)
        interval = chosen.get("interval") or DEFAULT_INTERVAL
        if interval not in allowed:
            interval = DEFAULT_INTERVAL if DEFAULT_INTERVAL in allowed else allowed[0]
        return {
            "start": self.first.isoformat(),
            "end": self.last.isoformat(),
            "interval": interval,
            "compare": chosen.get("compare") or DEFAULT_COMPARE,
        }

    def window(self) -> Window:
        chosen = self.values
        return periods.window_between(self.first, self.last, chosen["interval"], chosen["compare"])

    def key(self) -> str:
        """What a widget's numbers depend on: the window (to the hour) and the page's own parameters, for cache keys."""
        return self.window().key() + self.extra_key()

    def extra_key(self) -> str:
        return "".join(f"|{name}={value}" for name, value in sorted(self.extra.items()))

    def query(self, **changes: str) -> str:
        """The URL query of these filters and the page's own parameters with ``changes`` (a chip's options link to
        these); a change to "" leaves that parameter out."""
        params = QueryDict(mutable=True)
        params.update({name: value for name, value in {**self.values, **self.extra, **changes}.items() if value})
        return params.urlencode()

    def extra_query(self) -> str:
        """The page's own parameters alone (a widget that doesn't follow the dates still gets them)."""
        params = QueryDict(mutable=True)
        params.update(self.extra)
        return params.urlencode()

    def picker(self) -> DateRangePicker:
        """The toolbar's date range control; Apply submits the toolbar's form."""
        return date_range_picker("start", "end", self.first, self.last, presets=PRESETS, submit=True)

    def chips(self) -> list[dict[str, Any]]:
        """The interval and comparison chips: label, the chosen option's label, every option with its link."""
        chosen = self.values
        allowed = allowed_intervals(self.days)
        made = []
        for name, choices, label in (
            ("interval", [c for c in INTERVALS if c[0] in allowed], ""),
            ("compare", COMPARISONS, _("Compare")),
        ):
            options = [
                {"label": text, "query": self.query(**{name: value}), "current": value == chosen[name]}
                for value, text in choices
            ]
            current = next((text for value, text in choices if value == chosen[name]), "")
            made.append({"name": name, "label": label, "value": current, "options": options})
        return made
