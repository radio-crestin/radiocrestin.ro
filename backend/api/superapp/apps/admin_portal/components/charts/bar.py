"""A bar chart: one column per category, the series stacked (default) or side by side; a dashed series is drawn as
a comparison line across the columns.

    BarChart(
        categories=["Mon", "Tue", "Wed"],
        series=[Series(_("Card"), [("Mon", 12), ("Tue", 9), ("Wed", 14)]),
                Series(_("SEPA"), [("Mon", 3), ("Tue", 5), ("Wed", 2)], color="chart-2")],
    )

A series' values are matched to the categories by their x when every category is among them, else by position.
Hovering a column highlights it (--chart-band) and shows each series' value and the total. A narrow chart names the
categories that get an x label, all shown at any width, and maybe their text (the tooltip keeps the category's):
`x_ticks=(0, 10, 20, 29)`, `x_ticks={0: "00", 6: "06", 12: "12", 18: "18", 23: "23"}`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from django.utils.translation import gettext as _

from .base import AXIS_ROW, Chart, new_id, summary, table, tooltip_data, x_axis, x_names, y_axis
from .formats import Format
from .labels import XFormat, is_dated
from .line import YAxis, _legend
from .scale import VIEW_W, band, bar_path, line_path
from .series import Series

if TYPE_CHECKING:
    from collections.abc import Sequence

    from django.utils.functional import Promise

FILL = 0.62  # how much of its column a bar (or a group of bars) takes
GAP = 4  # between bars of a group, in plot units


def aligned(series: Series, categories: Sequence[Any]) -> list[float | None]:
    """The series' value for each category: by x when every category is among its points, else by position."""
    ys = series.ys
    by_x = dict(zip(series.xs, ys, strict=True))
    if categories and all(c in by_x for c in categories):
        values = [by_x[c] for c in categories]
    else:
        values = [ys[i] if i < len(ys) else None for i in range(len(categories))]
    return [float(v) if v is not None else None for v in values]


@dataclass(frozen=True, eq=False)
class BarChart(Chart):
    categories: Sequence[Any] = ()
    series: Sequence[Series] = ()
    stacked: bool = True
    height: int = 180
    y_format: Format = Format.number()
    x_format: XFormat = None
    y_axis: YAxis = "right"
    grid: bool = True
    title: str | Promise | None = None
    legend: bool | None = None
    label: str | Promise | None = None
    x_ticks: Sequence[int] | Mapping[int, str] = ()  # the categories (indexes) labelled at every width, and the text

    template_name: ClassVar[str] = "components/charts/bar.html"

    def kind(self) -> str:
        return _("Bar chart")

    def get_context(self) -> dict[str, Any]:
        uid, series, categories = new_id(), list(self.series), list(self.categories)
        context: dict[str, Any] = {"chart": self, "uid": uid, "height": self.height, "title": self.title}
        if not categories or not series or all(s.empty for s in series):
            return {**context, "empty": True, "empty_text": _("No data for this period.")}
        how = self.x_format or ("date" if is_dated(categories) else None)
        names, headers = x_names(categories, how, short=True), x_names(categories, how, short=False)
        if isinstance(self.x_ticks, Mapping):
            names = [self.x_ticks.get(index, name) for index, name in enumerate(names)]
        values = [aligned(s, categories) for s in series]
        bars = [k for k, s in enumerate(series) if not s.dashed]
        plot_h = max(self.height - AXIS_ROW, 40)
        scale, ticks, axis_w = y_axis(self._extent(values, bars), self.y_format, plot_h)
        zero = scale.y(0.0)
        count = len(categories)
        shapes: list[dict[str, Any]] = []
        for i in range(count):
            left, width = band(i, count)
            shapes += self._stack(i, left, width, values, bars, series, scale) if self.stacked else self._group(
                i, left, width, values, bars, series, scale, zero
            )
        centres = [band(i, count)[0] + band(i, count)[1] / 2 for i in range(count)]
        lines = [
            {"color": series[k].color, "line": line_path((centres[i], scale.y(v) if v is not None else None) for i, v in enumerate(values[k]))}
            for k, s in enumerate(series)
            if s.dashed
        ]
        rows = [[scale.y(v) if s.dashed and v is not None else None for v in values[k]] for k, s in enumerate(series)]
        filled = [Series(s.name, list(zip(categories, values[k], strict=True)), s.color, s.dashed) for k, s in enumerate(series)]
        return {
            **context,
            "empty": False,
            "view_w": VIEW_W,
            "plot_h": plot_h,
            "ticks": ticks,
            "axis_w": axis_w,
            "x_labels": x_axis(names, centres, ends=False, chosen=list(self.x_ticks)),
            "band_w": round(VIEW_W / count, 2),
            "bars": shapes,
            "lines": lines,
            "dots": [{"index": k, "color": s.color} for k, s in enumerate(series) if s.dashed],
            "legend": _legend(series) if (self.legend is None and len(series) > 1) or self.legend else [],
            "data_json": tooltip_data("bar", headers, filled, self.y_format, rows),
            "summary": str(self.label or summary(self.kind(), filled, headers, self.y_format)),
            "table": table(_("Category"), filled, headers, self.y_format),
        }

    def _extent(self, values: list[list[float | None]], bars: list[int]) -> list[float]:
        """The values the scale must hold: each column's stacked totals, or every bar."""
        if not self.stacked:
            return [v for k, col in enumerate(values) for v in col if v is not None] or [0.0]
        ups = [sum(max(values[k][i] or 0.0, 0.0) for k in bars) for i in range(len(values[0]))]
        downs = [sum(min(values[k][i] or 0.0, 0.0) for k in bars) for i in range(len(values[0]))]
        dashed = [v for k, col in enumerate(values) if k not in bars for v in col if v is not None]
        return [*ups, *downs, *dashed]

    @staticmethod
    def _stack(i, left, width, values, bars, series, scale) -> list[dict[str, Any]]:  # noqa: ANN001, PLR0913
        """Column i's bars, stacked: positive ones up from zero, negative ones down; the top one rounded."""
        bar_w = width * FILL
        x = left + (width - bar_w) / 2
        shapes, up, down = [], 0.0, 0.0
        present = [k for k in bars if values[k][i]]
        top_k = next((k for k in reversed(present) if (values[k][i] or 0) > 0), None)
        for k in present:
            value = values[k][i] or 0.0
            start, end = (up, up + value) if value > 0 else (down + value, down)
            up, down = (end, down) if value > 0 else (up, start)
            path = bar_path(x, bar_w, scale.y(end), scale.y(start), radius=2.0 if k == top_k else 0.0)
            shapes.append({"path": path, "color": series[k].color})
        return shapes

    @staticmethod
    def _group(i, left, width, values, bars, series, scale, zero) -> list[dict[str, Any]]:  # noqa: ANN001, PLR0913
        """Column i's bars side by side, a small gap between them."""
        if not bars:
            return []
        inner = width * FILL
        bar_w = max((inner - GAP * (len(bars) - 1)) / len(bars), 1.0)
        start = left + (width - inner) / 2
        shapes = []
        for slot, k in enumerate(bars):
            value = values[k][i]
            if not value:
                continue
            x = start + slot * (bar_w + GAP)
            top, bottom = (scale.y(value), zero) if value > 0 else (zero, scale.y(value))
            shapes.append({"path": bar_path(x, bar_w, top, bottom, radius=2.0 if value > 0 else 0.0), "color": series[k].color})
        return shapes
