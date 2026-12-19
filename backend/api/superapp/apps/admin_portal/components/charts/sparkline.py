"""A sparkline: a small line without axes for a metric card or a table cell, `width` × `height` pixels.

    Sparkline(values=[12, 14, 9, None, 16], color="chart-1")

None is a gap. Screen readers hear the first and last value (`label` names what it is: "Payments, last 7 days").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar

from django.utils.translation import gettext as _

from .base import Chart
from .formats import Format, is_number
from .scale import line_path
from .series import check_color

if TYPE_CHECKING:
    from collections.abc import Sequence
    from decimal import Decimal

    from django.utils.functional import Promise

PAD = 2  # the stroke stays inside the box


@dataclass(frozen=True, eq=False)
class Sparkline(Chart):
    values: Sequence[int | float | Decimal | None] = field(default_factory=list)
    color: str = "chart-1"
    height: int = 28
    width: int = 120
    value_format: Format = Format.number()
    label: str | Promise | None = None

    template_name: ClassVar[str] = "components/charts/sparkline.html"

    def __post_init__(self) -> None:
        check_color(self.color)

    def get_context(self) -> dict[str, Any]:
        ys = [float(v) if is_number(v) else None for v in self.values]
        known = [y for y in ys if y is not None]
        context: dict[str, Any] = {"chart": self, "path": "", "mid": self.height / 2, "summary": str(self.label or _("No data for this period."))}
        if not known:
            return context
        low, high = min(known), max(known)
        span = (high - low) or 1.0
        step = (self.width - 2 * PAD) / max(len(ys) - 1, 1)
        rows = [round(self.height - PAD - (y - low) / span * (self.height - 2 * PAD), 2) if y is not None else None for y in ys]
        if high == low:  # a flat line sits in the middle
            rows = [self.height / 2 if y is not None else None for y in ys]
        points = [(round(PAD + i * step, 2), row) for i, row in enumerate(rows)]
        ends = {"first": self.value_format(known[0]), "last": self.value_format(known[-1]), "label": self.label}
        words = _("%(label)s: from %(first)s to %(last)s") if self.label else _("From %(first)s to %(last)s")
        context.update(path=line_path(points), summary=words % ends)
        return context
