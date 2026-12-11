"""A meter: one bar of the parts of a whole, with a legend of colour squares, values and shares.

    MeterChart(segments=[(_("Available"), 8200), (_("Pending"), 1300), (_("Reserved"), 400, "chart-4")],
               value_format=Format.currency("EUR"))

A segment is (label, value) or (label, value, colour token); without a colour the theme's order is used.
`rows=True` draws a breakdown (payments.md "Your overview": Payments): a 16 px bar, then a row per part (its colour,
its label, its value on the right) between dividers, no shares.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar

from django.utils.translation import gettext as _

from .base import Chart
from .formats import Format
from .parts import Segment, parts

if TYPE_CHECKING:
    from collections.abc import Sequence

    from django.utils.functional import Promise


@dataclass(frozen=True, eq=False)
class MeterChart(Chart):
    segments: Sequence[Segment] = field(default_factory=list)
    value_format: Format = Format.number()
    legend: bool = True
    rows: bool = False
    title: str | Promise | None = None
    label: str | Promise | None = None

    template_name: ClassVar[str] = "components/charts/meter.html"

    def get_context(self) -> dict[str, Any]:
        rows = parts(self.segments, self.value_format)
        x = 0.0
        for row in rows:
            row["x"], x = round(x, 3), x + row["share"]
            row["width"] = round(row["share"], 3)
        words = "; ".join(f"{r['label']} {r['text']} ({r['share_text']})" for r in rows)
        summary = str(self.label or self.title or _("Meter")) + (f": {words}" if words else "")
        return {"chart": self, "rows": rows, "empty": not any(r["value"] for r in rows), "summary": summary}
