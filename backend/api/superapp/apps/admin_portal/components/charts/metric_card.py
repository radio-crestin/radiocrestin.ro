"""A metric card: a KPI's title (with an (i) tooltip), its value, the change against the previous period, a chart,
and "Updated 3:28 PM" · "View more" at the foot.

    MetricCard(_("Gross volume"), Decimal("12480.50"), Format.currency("EUR"), previous=Decimal("11900"),
               chart=Sparkline(values=daily), info=_("Payments before refunds and fees."), href=url,
               updated=timezone.now())

The change is `delta` (percent) when given, else worked out from `previous`; it reads "+4.9%" in green or "−0.3%" in
red, with its sign, so colour is never the only signal; from a previous value of zero it reads "+∞" (or "−∞"). `invert=True` for a metric where down is good (refunds,
churn). `selected=True` draws the card's 2 px accent border (a chosen card of a set).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Any, ClassVar, Final, Literal

from django.utils import formats, timezone
from django.utils.translation import gettext as _

from .base import Chart
from .formats import Format, is_number

if TYPE_CHECKING:
    from django.utils.functional import Promise

type Tone = Literal["ok", "bad", "neutral"]

DELTA = Format.percent(decimals=2)


def change(value: Any, previous: Any) -> float | None:
    """The change from `previous` to `value` in percent, or None (no previous value, or it was zero)."""
    if not (is_number(value) and is_number(previous)) or float(previous) == 0:
        return None
    return (float(value) - float(previous)) / abs(float(previous)) * 100


def delta_tone(delta: float, *, invert: bool = False) -> Tone:
    if round(delta, 2) == 0:
        return "neutral"
    return "ok" if (delta > 0) != invert else "bad"


INFINITE: Final = "∞"


def from_nothing(value: Any, previous: Any) -> float | None:
    """+1 or -1 when the previous value was zero and this one isn't (the change is infinite), else None."""
    if not (is_number(value) and is_number(previous)) or float(previous) != 0 or float(value) == 0:
        return None
    return 1.0 if float(value) > 0 else -1.0


def delta_text(delta: float) -> str:
    """"+2.45%", "−0.34%", "0.00%": always with its sign."""
    if round(delta, 2) == 0:
        return DELTA(0)
    text = DELTA(Decimal(str(delta)))  # a negative one already starts with its minus sign
    return f"+{text}" if delta > 0 else text


def updated_text(updated: Any) -> str:
    if isinstance(updated, dt.datetime):
        local = timezone.localtime(updated) if timezone.is_aware(updated) else updated
        same_day = local.date() == timezone.localdate()
        return formats.time_format(local, "TIME_FORMAT") if same_day else formats.date_format(local, "SHORT_DATETIME_FORMAT")
    return str(updated)


@dataclass(frozen=True, eq=False)
class MetricCard(Chart):
    title: str | Promise
    value: Any = None
    value_format: Format = Format.number()
    previous: Any = None
    delta: float | Decimal | None = None
    chart: Chart | None = None
    info: str | Promise | None = None
    href: str | None = None
    updated: dt.datetime | str | Promise | None = None
    selected: bool = False
    invert: bool = False

    template_name: ClassVar[str] = "components/charts/metric_card.html"

    def get_context(self) -> dict[str, Any]:
        delta = float(self.delta) if is_number(self.delta) else change(self.value, self.previous)
        infinite = from_nothing(self.value, self.previous) if delta is None else None
        if infinite is not None:
            text = f"+{INFINITE}" if infinite > 0 else f"−{INFINITE}"
        else:
            text = delta_text(delta) if delta is not None else ""
        signed = delta if delta is not None else infinite
        return {
            "card": self,
            "value_text": self.value_format(self.value if is_number(self.value) else None),
            "delta": delta,
            "delta_text": text,
            "delta_tone": delta_tone(signed, invert=self.invert) if signed is not None else "neutral",
            "previous_text": self.value_format(self.previous) if is_number(self.previous) else "",
            "updated_text": updated_text(self.updated) if self.updated else "",
        }
