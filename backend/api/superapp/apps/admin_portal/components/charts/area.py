"""An area chart: a line chart whose solid series are filled below, fading from 16 % of their colour to none.
The same arguments as LineChart; a dashed comparison series stays a line.

    AreaChart(series=[Series(_("Payments"), points)], y_format=Format.compact())
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from django.utils.translation import gettext as _

from .line import LineChart


@dataclass(frozen=True, eq=False)
class AreaChart(LineChart):
    template_name: ClassVar[str] = "components/charts/area.html"
    filled: ClassVar[bool] = True

    def kind(self) -> str:
        return _("Area chart")
