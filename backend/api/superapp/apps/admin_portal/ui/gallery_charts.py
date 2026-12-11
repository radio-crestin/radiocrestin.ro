"""The gallery's charts (themes/base/templates/ui/gallery/sections/charts.html): every chart of components/charts/ with
sample data, the same on every load (no randomness), so screenshots compare."""

from __future__ import annotations

import datetime as dt
import math
from decimal import Decimal
from typing import Any

from django.utils import timezone
from django.utils.translation import gettext as _

from superapp.apps.admin_portal.components.charts import (
    AreaChart,
    BarChart,
    ChartSkeleton,
    DonutChart,
    Format,
    LineChart,
    MeterChart,
    MetricCard,
    Series,
    Sparkline,
)

DAYS = 28


def wave(i: int, base: float, swing: float, phase: float = 0.0) -> float:
    """A steady made-up daily figure: a weekly rhythm on a slow rise."""
    return round(base * (1 + i / 60) + swing * math.sin(i / 7 * 2 * math.pi + phase) + swing / 3 * math.cos(i * 1.7), 2)


def daily(start: dt.date, base: float, swing: float, phase: float = 0.0) -> list[tuple[dt.date, Decimal]]:
    return [(start + dt.timedelta(days=i), Decimal(str(wave(i, base, swing, phase)))) for i in range(DAYS)]


def chart_samples() -> dict[str, Any]:
    today = timezone.localdate()
    start = today - dt.timedelta(days=DAYS - 1)
    volume = daily(start, 3200, 900)
    previous = daily(start - dt.timedelta(days=DAYS), 2900, 800, phase=0.6)
    with_gap = [(x, None if 9 <= i <= 11 else y) for i, (x, y) in enumerate(volume)]
    eur = Format.currency("EUR")
    weeks = [start + dt.timedelta(days=7 * w) for w in range(4)]
    hours = [
        (timezone.make_aware(dt.datetime.combine(today, dt.time(h))), round(40 + 30 * math.sin(h / 24 * 2 * math.pi - 1.8)))
        for h in range(24)
    ]
    return {
        "line": LineChart(
            series=[
                Series(_("Gross volume"), volume),
                Series(_("Previous period"), previous, color="chart-compare", dashed=True),
            ],
            y_format=eur,
            title=_("Gross volume"),
            live=True,
        ),
        "area": AreaChart(series=[Series(_("Net volume"), volume, color="chart-2")], y_format=Format.compact(), title=_("Net volume")),
        "gaps": LineChart(series=[Series(_("Payments"), with_gap, color="chart-3")], y_format=eur, title=_("A gap in the data")),
        "hours": AreaChart(series=[Series(_("Requests"), hours, color="chart-1")], x_format="time", title=_("Today, by hour")),
        "bars": BarChart(
            categories=weeks,
            series=[
                Series(_("Card"), [(w, 120 + 14 * i) for i, w in enumerate(weeks)]),
                Series(_("SEPA debit"), [(w, 60 + 9 * (i % 2)) for i, w in enumerate(weeks)], color="chart-3"),
                Series(_("Wallets"), [(w, 25 + 6 * i) for i, w in enumerate(weeks)], color="chart-4"),
            ],
            title=_("Payments by method, weekly"),
        ),
        "grouped": BarChart(
            categories=[_("Berlin"), _("Hamburg"), _("Munich"), _("Cologne")],
            series=[
                Series(_("This year"), [("", 42_000), ("", 31_500), ("", 27_800), ("", 12_100)]),
                Series(_("Last year"), [("", 36_000), ("", 33_000), ("", 21_000), ("", 9_800)], color="chart-compare"),
            ],
            stacked=False,
            y_format=eur,
            title=_("Revenue by site"),
        ),
        "empty": LineChart(series=[Series(_("Disputes"), [])], title=_("Disputes")),
        "skeleton": ChartSkeleton(180),
        "meter": MeterChart(
            segments=[(_("Available"), Decimal("8200")), (_("Pending"), Decimal("1300")), (_("Reserved"), Decimal("400"), "chart-4")],
            value_format=eur,
            title=_("Balance"),
        ),
        "donut": DonutChart(
            segments=[(_("Card"), 640), (_("SEPA debit"), 220), (_("Wallets"), 90), (_("Bank transfer"), 40), (_("Klarna"), 25), (_("Cash"), 10)],
            value_format=Format.number(),
            center_label=_("Payments"),
            title=_("Payments by method"),
        ),
        "metrics": [
            MetricCard(
                _("Gross volume"), sum(y for _x, y in volume), eur, previous=sum(y for _x, y in previous),
                chart=Sparkline(values=[y for _x, y in volume], label=_("Gross volume, last 28 days")),
                info=_("Payments before refunds and fees."), href="#g-charts", updated=timezone.now(), selected=True,
            ),
            MetricCard(
                _("Refunds"), Decimal("412.30"), eur, previous=Decimal("380.00"), invert=True,
                chart=Sparkline(values=[3, 4, 2, 5, 4, 6, 5, 7], color="chart-5"), updated=timezone.now(),
            ),
            MetricCard(_("Conversion"), 3.42, Format.percent(), delta=-0.34, info=_("Paid checkouts out of all started.")),
            MetricCard(_("New customers"), 128, previous=None, href="#g-charts"),
        ],  # fmt: skip
        "spark": Sparkline(values=[12, 14, 9, None, 16, 18, 15, 21], color="chart-2", label=_("Orders")),
    }
