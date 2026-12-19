"""The arithmetic of a chart, as small pure functions: round ticks, a value's height, where each point sits, the
SVG paths. Charts draw on a plot VIEW_W wide (the SVG stretches it to its box) and exactly as tall as it is on the
page, so heights are pixels and widths are fractions.

    nice_ticks(0, 1430)                 [0, 500, 1000, 1500]
    nice_ticks(0, 1081)                 [0, 250, 500, 750, 1000, 1250]
    Scale(ticks, top=8, bottom=148)     .y(750) -> the pixel row of 750
    point_x(2, 5)                       500.0 (the third of five points, evenly spaced)
    line_path([(0, 10), (500, None), (1000, 4)])   "M0 10M1000 4h0" (a gap splits the line)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

VIEW_W: Final = 1000
MULTIPLES: Final = (1, 2, 2.5, 5, 10)

type Point = tuple[float, float | None]


def candidate_steps(span: float, count: int) -> list[float]:
    """Round steps (1, 2, 2.5 or 5 times a power of ten) near the one that cuts `span` into `count` parts."""
    raw = span / max(count, 1)
    if raw <= 0 or not math.isfinite(raw):
        return [1.0]
    magnitude = 10 ** math.floor(math.log10(raw))
    return [m * magnitude * scale for scale in (0.1, 1, 10) for m in MULTIPLES[:-1]]


def _fit(low: float, high: float, step: float) -> tuple[float, float]:
    return math.floor(low / step + 1e-9) * step, math.ceil(high / step - 1e-9) * step


def nice_ticks(low: float, high: float, count: int = 4) -> list[float]:
    """Round ticks from at or below `low` to at or above `high`, always with zero (a scale that starts above zero
    makes small changes look big): the round step whose number of parts is nearest `count`, then the one that wastes
    the least room above the highest value."""
    low, high = min(low, high, 0.0), max(low, high, 0.0)
    if low == high:
        high = 1.0

    def cost(step: float) -> tuple[float, float]:
        start, end = _fit(low, high, step)
        return abs(round((end - start) / step) - count), (end - start) - (high - low)

    step = min(candidate_steps(high - low, count), key=cost)
    start, end = _fit(low, high, step)
    return [_clean(start + i * step) for i in range(round((end - start) / step) + 1)]


def _clean(value: float) -> float:
    """0.30000000000000004 -> 0.3; -0.0 -> 0.0; whole numbers as such (1000.0 stays a float)."""
    return round(value, 10) + 0.0


@dataclass(frozen=True)
class Scale:
    """Values to pixel rows: the first tick at `bottom`, the last at `top`."""

    ticks: Sequence[float]
    top: float
    bottom: float

    def y(self, value: float) -> float:
        low, high = self.ticks[0], self.ticks[-1]
        return round(self.bottom - (value - low) / (high - low) * (self.bottom - self.top), 2)


def point_x(index: int, count: int) -> float:
    """Where point `index` of `count` sits across the plot: the first at 0, the last at VIEW_W."""
    return round(index / (count - 1) * VIEW_W, 2) if count > 1 else VIEW_W / 2


def band(index: int, count: int) -> tuple[float, float]:
    """The column of category `index` of `count`: its left edge and width."""
    width = VIEW_W / max(count, 1)
    return round(index * width, 2), round(width, 2)


def percent(value: float, whole: float) -> str:
    """`value` as a percentage of `whole`, for SVG attributes ("37.5")."""
    return f"{value / whole * 100:.3f}".rstrip("0").rstrip(".")


def pct(x: float) -> str:
    """A plot x as a percentage of the plot's width, for SVG attributes ("37.5")."""
    return percent(x, VIEW_W)


def segments(points: Iterable[Point]) -> list[list[tuple[float, float]]]:
    """The runs of points without a gap (a None value ends a run)."""
    runs: list[list[tuple[float, float]]] = [[]]
    for x, y in points:
        if y is None:
            if runs[-1]:
                runs.append([])
        else:
            runs[-1].append((x, y))
    return [run for run in runs if run]


def _xy(x: float, y: float) -> str:
    return f"{x:g} {y:g}"


def line_path(points: Iterable[Point]) -> str:
    """An SVG path through the points; a gap starts a new piece, a lone point is a dot (h0 with round caps)."""
    parts = []
    for run in segments(points):
        head, *rest = run
        parts.append(f"M{_xy(*head)}" + ("".join(f"L{_xy(*p)}" for p in rest) if rest else "h0"))
    return "".join(parts)


def area_path(points: Iterable[Point], base: float) -> str:
    """The area under each piece of the line, down to the row `base` (zero)."""
    parts = []
    for run in segments(points):
        (x0, _), (x1, _) = run[0], run[-1]
        parts.append(f"M{x0:g} {base:g}" + "".join(f"L{_xy(*p)}" for p in run) + f"L{x1:g} {base:g}Z")
    return "".join(parts)


def bar_path(x: float, width: float, top: float, bottom: float, radius: float = 2.0) -> str:
    """A bar from row `top` down to row `bottom`, its top corners rounded (none when it is too small for them)."""
    height = bottom - top
    r = min(radius, width / 2, abs(height) / 2)
    if height <= 0:
        return ""
    if r <= 0:
        return f"M{x:g} {bottom:g}V{top:g}H{x + width:g}V{bottom:g}Z"
    return (
        f"M{x:g} {bottom:g}V{top + r:g}Q{x:g} {top:g} {x + r:g} {top:g}H{x + width - r:g}"
        f"Q{x + width:g} {top:g} {x + width:g} {top + r:g}V{bottom:g}Z"
    )


def label_indexes(count: int, most: int = 6) -> list[int]:
    """Which points get an x label: all of a few, else the ends and evenly spaced ones between."""
    if count <= most:
        return list(range(count))
    step = (count - 1) / (most - 1)
    return sorted({round(i * step) for i in range(most)})
