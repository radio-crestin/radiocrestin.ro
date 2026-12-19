"""How a chart names its x values: short under the axis ("3 Jan"), in full in the tooltip and the data table
("3 Jan 2026"). Dates follow the active language's formats (FORMAT_MODULE_PATH: ui/formats/), month names
abbreviated on the axis.

    x_label(date(2026, 1, 3), "date", short=True)        "3 Jan"
    x_label(datetime(2026, 1, 3, 15), "time", short=True) "15:00"
    x_label(date(2026, 1, 1), "month")                   "January 2026"
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from django.utils import dateformat, formats, timezone

from .formats import grouped, is_number, places

XFormat = Literal["date", "time", "month"] | None


def _abbreviated(name: str) -> str:
    """The language's format `name` with month names abbreviated ("j F" -> "j M")."""
    return str(formats.get_format(name)).replace("F", "M")


def x_label(x: Any, how: XFormat = None, *, short: bool = False) -> str:
    if isinstance(x, dt.datetime):
        local = timezone.localtime(x) if timezone.is_aware(x) else x
        if how in (None, "time"):
            return formats.time_format(local, "TIME_FORMAT") if short else formats.date_format(local, "DATETIME_FORMAT")
        x = local.date()
    if isinstance(x, dt.date):
        if how == "month":
            return dateformat.format(x, _abbreviated("YEAR_MONTH_FORMAT")) if short else formats.date_format(x, "YEAR_MONTH_FORMAT")
        return dateformat.format(x, _abbreviated("MONTH_DAY_FORMAT")) if short else formats.date_format(x, "DATE_FORMAT")
    if is_number(x):
        return grouped(x, places(x, 2))
    return str(x)


def is_dated(xs: list[Any]) -> bool:
    return bool(xs) and all(isinstance(x, dt.date) for x in xs)
