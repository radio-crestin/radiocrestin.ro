"""One line or set of bars of a chart: a name, its points and a colour token.

    Series(_("Gross volume"), [(date(2026, 1, 1), 1240), (date(2026, 1, 2), None), ...])
    Series(_("Previous period"), previous, color="chart-compare", dashed=True)

x is a date, datetime, text or number; y a number (int, float, Decimal) or None for a gap. Colours are the theme's
chart tokens only (`chart-1` … `chart-6`, `chart-compare`), drawn as var(--chart-N): never a colour value.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final

from .formats import is_number

if TYPE_CHECKING:
    from collections.abc import Sequence
    from decimal import Decimal

    from django.utils.functional import Promise

COLORS: Final = ("chart-1", "chart-2", "chart-3", "chart-4", "chart-5", "chart-6", "chart-compare")
PALETTE: Final = COLORS[:6]


def check_color(color: str) -> str:
    if color not in COLORS:
        raise ValueError(f"{color!r} is not a chart colour token; use one of {', '.join(COLORS)}.")
    return color


def cycle_color(index: int) -> str:
    """The theme's categorical order: the n-th series' colour when none was given."""
    return PALETTE[index % len(PALETTE)]


@dataclass(frozen=True)
class Series:
    name: str | Promise
    points: Sequence[tuple[Any, int | float | Decimal | None]] = field(default_factory=list)
    color: str = "chart-1"
    dashed: bool = False

    def __post_init__(self) -> None:
        check_color(self.color)

    @property
    def xs(self) -> list[Any]:
        return [x for x, _y in self.points]

    @property
    def ys(self) -> list[int | float | Decimal | None]:
        """The values, a value that is not a number as a gap (None)."""
        return [y if is_number(y) else None for _x, y in self.points]

    @property
    def empty(self) -> bool:
        return all(y is None for y in self.ys)
