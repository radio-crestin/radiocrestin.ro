"""What an empty chart stands in for: the shape of its kind in grey, with no data in it. A dashboard widget with
nothing to show draws one under its empty sentence (ui/dashboard/widget.html): a faded chart of what would be there
tells more than a "No data" box.

    ChartPlaceholder("bar")        # line, area, bar, meter, donut, metric or list

Always the same drawing (no random heights), in the theme's border greys at low opacity (never a data colour),
hidden from screen readers and the pointer: the words over it say what is missing. SVG attributes and classes only,
no style=, for the CSP.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Final

from .base import Chart

KINDS: Final = ("line", "area", "bar", "meter", "donut", "metric", "list")
# In a 100 × 60 box (stretched to the card): a gentle rise with a dip, and its fill down to the baseline.
LINE: Final = "M0,44 C10,42 16,30 26,32 S40,46 52,38 S70,18 80,22 S94,16 100,12"
AREA: Final = LINE + " L100,60 L0,60 Z"
BAR_HEIGHTS: Final = (34, 52, 40, 64, 46, 58, 38, 70, 50, 62, 44, 56)  # percent of the box, left to right
BAR_GAP: Final = 3  # of the box's 100, between bars


@dataclass(frozen=True, eq=False)
class ChartPlaceholder(Chart):
    kind: str = "line"  # one of KINDS; anything else draws a line

    template_name: ClassVar[str] = "components/charts/placeholder.html"

    def get_context(self) -> dict[str, Any]:
        kind = self.kind if self.kind in KINDS else "line"
        width = (100 - BAR_GAP * (len(BAR_HEIGHTS) - 1)) / len(BAR_HEIGHTS)
        bars = [
            {"x": round(index * (width + BAR_GAP), 2), "y": round(60 - height * 0.6, 2), "w": round(width, 2),
             "h": round(height * 0.6, 2)}
            for index, height in enumerate(BAR_HEIGHTS)
        ]  # fmt: skip
        return {"kind": kind, "line": LINE, "area": AREA, "bars": bars}
