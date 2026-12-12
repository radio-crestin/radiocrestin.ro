"""A chart's skeleton: the same height as the chart it stands for, for a chart that loads as a fragment.

    ChartSkeleton(180)
    {% include "components/charts/skeleton.html" with height=180 %}
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

from .base import Chart


@dataclass(frozen=True, eq=False)
class ChartSkeleton(Chart):
    height: int = 180

    template_name: ClassVar[str] = "components/charts/skeleton.html"

    def get_context(self) -> dict[str, Any]:
        return {"height": self.height}
