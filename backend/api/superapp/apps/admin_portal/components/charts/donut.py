"""A donut: the parts of a whole as a ring, the total (or `center_label`'s figure) in the middle, a legend beside.

    DonutChart(segments=[(_("Card"), 640), (_("SEPA"), 220), (_("Wallets"), 90)],
               value_format=Format.currency("EUR"), center_label=_("Total"))

Never more than five slices: from the sixth on, the smaller ones are one "Other" slice.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Final

from django.utils.translation import gettext as _

from .base import Chart
from .formats import Format
from .parts import Segment, parts

if TYPE_CHECKING:
    from collections.abc import Sequence

    from django.utils.functional import Promise

MOST: Final = 5
CENTRE: Final = 60  # the ring's centre in its 120 × 120 box
OUTER: Final = 58
INNER: Final = 42
GAP: Final = 0.012  # radians between slices


def _at(radius: float, angle: float) -> str:
    return f"{CENTRE + radius * math.sin(angle):.2f} {CENTRE - radius * math.cos(angle):.2f}"


def ring_path(start: float, end: float) -> str:
    """A slice of the ring from `start` to `end` (radians, clockwise from twelve o'clock)."""
    if end - start >= 2 * math.pi - 1e-6:  # the whole ring: two halves (one arc can't close on itself)
        return ring_path(0, math.pi) + ring_path(math.pi, 2 * math.pi)
    large = 1 if end - start > math.pi else 0
    return (
        f"M{_at(OUTER, start)}A{OUTER} {OUTER} 0 {large} 1 {_at(OUTER, end)}"
        f"L{_at(INNER, end)}A{INNER} {INNER} 0 {large} 0 {_at(INNER, start)}Z"
    )


@dataclass(frozen=True, eq=False)
class DonutChart(Chart):
    segments: Sequence[Segment] = field(default_factory=list)
    value_format: Format = Format.number()
    center_label: str | Promise | None = None
    size: int = 160
    legend: bool = True
    title: str | Promise | None = None
    label: str | Promise | None = None

    template_name: ClassVar[str] = "components/charts/donut.html"

    def get_context(self) -> dict[str, Any]:
        rows = parts(self.segments, self.value_format, most=MOST)
        shown = [r for r in rows if r["value"] > 0]
        angle = 0.0
        gap = GAP if len(shown) > 1 else 0.0
        for row in shown:
            sweep = row["share"] / 100 * 2 * math.pi
            row["path"] = ring_path(angle + gap / 2, angle + max(sweep - gap / 2, gap))
            angle += sweep
        total = sum(r["value"] for r in rows)
        words = "; ".join(f"{r['label']} {r['text']} ({r['share_text']})" for r in rows)
        summary = str(self.label or self.title or _("Donut chart")) + (f": {words}" if words else "")
        return {
            "chart": self,
            "rows": rows,
            "slices": shown,
            "empty": not shown,
            # The middle holds about nine characters: a longer total in its short form ("€12.5K").
            "total_text": full if len(full := self.value_format(total)) <= 9 else self.value_format.short(total),
            "summary": summary,
        }
