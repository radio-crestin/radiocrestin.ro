"""A dashboard's time window (the toolbar's Date range, interval and Compare: filters.py): a date range, its buckets
(hours, days, weeks or months) and the period it is compared with, all in the current time zone. A widget gets it as
``query.window`` and counts per bucket with it:

    rows = Payment.objects.filter(window.created_q()).annotate(bucket=Trunc("created", window.interval))
    points = [(bucket, totals.get(bucket, 0)) for bucket in window.buckets()]
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

HOUR, DAY, WEEK, MONTH = "hour", "day", "week", "month"
INTERVALS = (HOUR, DAY, WEEK, MONTH)

TODAY = "today"
LAST_7_DAYS = "last_7_days"
LAST_4_WEEKS = "last_4_weeks"
LAST_3_MONTHS = "last_3_months"
MONTH_TO_DATE = "month_to_date"
YEAR_TO_DATE = "year_to_date"

PREVIOUS_PERIOD = "previous_period"
PREVIOUS_YEAR = "previous_year"
NO_COMPARISON = "none"


def local_midnight(day: date) -> datetime:
    return timezone.make_aware(datetime.combine(day, time.min))


def bucket_start(moment: datetime, interval: str) -> datetime:
    """The start of the bucket ``moment`` falls in, in the current time zone."""
    local = timezone.localtime(moment)
    if interval == HOUR:
        return local.replace(minute=0, second=0, microsecond=0)
    day = local.date()
    if interval == WEEK:
        day -= timedelta(days=day.weekday())
    elif interval == MONTH:
        day = day.replace(day=1)
    return local_midnight(day)


def next_bucket(start: datetime, interval: str) -> datetime:
    if interval == HOUR:
        return start + timedelta(hours=1)
    if interval == DAY:
        return local_midnight(timezone.localtime(start).date() + timedelta(days=1))
    if interval == WEEK:
        return local_midnight(timezone.localtime(start).date() + timedelta(days=7))
    day = timezone.localtime(start).date()
    return local_midnight(date(day.year + day.month // 12, day.month % 12 + 1, 1))


def shift_year(moment: datetime, years: int = -1) -> datetime:
    local = timezone.localtime(moment)
    try:
        return local.replace(year=local.year + years)
    except ValueError:  # Feb 29
        return local.replace(year=local.year + years, day=28)


@dataclass(frozen=True)
class Window:
    """[start, end) bucketed by ``interval``, compared with [compare_start, compare_end) when they are set."""

    start: datetime
    end: datetime
    interval: str
    compare_start: datetime | None = None
    compare_end: datetime | None = None

    @property
    def compared(self) -> bool:
        return self.compare_start is not None and self.compare_end is not None

    def buckets(self) -> list[datetime]:
        return list(_buckets(self.start, self.end, self.interval))

    def compare_buckets(self) -> list[datetime]:
        if not self.compared:
            return []
        return list(_buckets(self.compare_start, self.compare_end, self.interval))[: len(self.buckets())]

    def created_q(self, field: str = "created") -> Q:
        """Rows created in the window or the period it is compared with."""
        q = Q(**{f"{field}__gte": self.start, f"{field}__lt": self.end})
        if self.compared:
            q |= Q(**{f"{field}__gte": self.compare_start, f"{field}__lt": self.compare_end})
        return q

    def key(self) -> str:
        """What the window's numbers depend on, for cache keys."""
        compare = f"{self.compare_start:%Y%m%d%H}-{self.compare_end:%Y%m%d%H}" if self.compared else "-"
        return f"{self.start:%Y%m%d%H}-{self.end:%Y%m%d%H}-{self.interval}-{compare}"


def _buckets(start: datetime, end: datetime, interval: str) -> Iterator[datetime]:
    current = bucket_start(start, interval)
    while current < end:
        yield current
        current = next_bucket(current, interval)


def window_for(range_key: str, interval: str, compare: str, now: datetime | None = None) -> Window:
    """The window of a range preset ("last_7_days", ...) ending now, bucketed by ``interval``."""
    now = timezone.localtime(now or timezone.now())
    today = now.date()
    tomorrow = local_midnight(today + timedelta(days=1))
    # Hours stop at the current one (the chart ends at "now"); days, weeks and months at the end of today.
    end = bucket_start(now, HOUR) + timedelta(hours=1) if interval == HOUR else tomorrow
    starts = {
        TODAY: today,
        LAST_7_DAYS: today - timedelta(days=6),
        LAST_4_WEEKS: today - timedelta(days=27),
        LAST_3_MONTHS: today - timedelta(days=89),
        MONTH_TO_DATE: today.replace(day=1),
        YEAR_TO_DATE: today.replace(month=1, day=1),
    }
    start = local_midnight(starts.get(range_key, starts[LAST_7_DAYS]))
    if compare == PREVIOUS_PERIOD:
        length = tomorrow - start  # whole days: today compares with yesterday up to the same hour
        return Window(start, end, interval, start - length, end - length)
    if compare == PREVIOUS_YEAR:
        return Window(start, end, interval, shift_year(start), shift_year(end))
    return Window(start, end, interval)


def window_between(first: date, last: date, interval: str, compare: str, now: datetime | None = None) -> Window:
    """The window of the days ``first`` to ``last`` (both included: the date range control's Start and End), bucketed
    by ``interval``; an hourly window that ends today stops at the current hour (the chart ends at "now")."""
    now = timezone.localtime(now or timezone.now())
    start = local_midnight(first)
    after = local_midnight(last + timedelta(days=1))
    end = bucket_start(now, HOUR) + timedelta(hours=1) if interval == HOUR and last == now.date() else after
    if compare == PREVIOUS_PERIOD:
        length = after - start  # whole days: today compares with yesterday up to the same hour
        return Window(start, end, interval, start - length, end - length)
    if compare == PREVIOUS_YEAR:
        return Window(start, end, interval, shift_year(start), shift_year(end))
    return Window(start, end, interval)
