"""A line chart: one line per series, a dashed comparison series, round ticks and their labels on the right (or the
left; or "ends": only the highest and the lowest, written at the top left and just above the baseline, the plot
starting after them, as a metric card draws them).

    LineChart(
        series=[Series(_("Gross volume"), this_week), Series(_("Previous period"), last_week, "chart-compare", dashed=True)],
        y_format=Format.currency("EUR"),
    )

Points are evenly spaced and series are aligned by position: the comparison period's first day sits under this
period's first day (the x labels are the first series'). A None value is a gap in the line. The chart is exactly
`height` pixels tall (its x labels included) in every state: drawn, empty ("No data for this period.") and as its
skeleton (ChartSkeleton(height)).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from django.utils.translation import gettext as _

from .base import AXIS_ROW, ENDS_TOP, PAD_TOP, Chart, new_id, summary, table, tooltip_data, x_axis, x_names, y_axis
from .formats import Format
from .labels import XFormat
from .scale import VIEW_W, area_path, line_path, pct, percent, point_x

if TYPE_CHECKING:
    from collections.abc import Sequence

    from django.utils.functional import Promise

    from .series import Series

YAxis = Literal["right", "left"] | None  # a bar chart's
LineYAxis = Literal["right", "left", "ends"] | None


@dataclass(frozen=True, eq=False)
class LineChart(Chart):
    series: Sequence[Series] = ()
    height: int = 180
    y_format: Format = Format.number()
    x_format: XFormat = "date"
    y_axis: LineYAxis = "right"
    grid: bool = True
    title: str | Promise | None = None
    live: bool = False  # the first series' last point as a dot with a soft halo (today's figure)
    legend: bool | None = None  # None: a legend when there are two series or more
    label: str | Promise | None = None  # what screen readers hear instead of the generated summary

    template_name: ClassVar[str] = "components/charts/line.html"
    filled: ClassVar[bool] = False

    def kind(self) -> str:
        return _("Line chart")

    def get_context(self) -> dict[str, Any]:
        uid, series = new_id(), list(self.series)
        context: dict[str, Any] = {"chart": self, "uid": uid, "height": self.height, "title": self.title}
        if not series or all(s.empty for s in series):
            return {**context, "empty": True, "empty_text": _("No data for this period.")}
        count = max(len(s.points) for s in series)
        source = series[0] if len(series[0].points) == count else max(series, key=lambda s: len(s.points))
        names, headers = x_names(source.xs, self.x_format, short=True), x_names(source.xs, self.x_format, short=False)
        plot_h = max(self.height - AXIS_ROW, 40)
        values = [float(y) for s in series for y in s.ys if y is not None]
        ends = self.y_axis == "ends"
        scale, ticks, axis_w = y_axis(values, self.y_format, plot_h, top=ENDS_TOP if ends else PAD_TOP)
        positions = [point_x(i, count) for i in range(count)]
        rows = [[scale.y(float(y)) if y is not None else None for y in s.ys] + [None] * (count - len(s.ys)) for s in series]
        base = scale.y(0.0)
        drawn = [
            {
                "color": s.color,
                "dashed": s.dashed,
                "line": line_path(zip(positions, row, strict=True)),
                "area": area_path(zip(positions, row, strict=True), base) if self.filled and not s.dashed else "",
                "gradient": f"{uid}-g{k}",
            }
            for k, (s, row) in enumerate(zip(series, rows, strict=True))
        ]
        return {
            **context,
            "empty": False,
            "view_w": VIEW_W,
            "plot_h": plot_h,
            # "ends": no gridlines but the baseline (drawn across the labels' gutter too), the two labels.
            "ticks": [] if ends else ticks if self.grid or self.y_axis else [],
            "end_ticks": [ticks[-1], ticks[0]] if ends and ticks else [],
            "axis_w": axis_w,
            "x_labels": x_axis(names, positions, ends=True),
            # Comparison lines under the others.
            "drawn": sorted(drawn, key=lambda d: not d["dashed"]),
            "dots": [{"index": k, "color": s.color} for k, s in enumerate(series)],
            "live_dot": self._live(series, positions, rows, plot_h),
            "legend": _legend(series) if (self.legend is None and len(series) > 1) or self.legend else [],
            "data_json": tooltip_data("line", headers, series, self.y_format, rows),
            "summary": str(self.label or summary(self.kind(), series, headers, self.y_format)),
            "table": table(_("Date") if self.x_format else _("Label"), series, headers, self.y_format),
        }

    def _live(
        self, series: list[Series], positions: list[float], rows: list[list[float | None]], plot_h: int
    ) -> dict[str, Any] | None:
        if not self.live:
            return None
        last = next(((x, y) for x, y in zip(reversed(positions[: len(rows[0])]), reversed(rows[0])) if y is not None), None)
        return {"pct": pct(last[0]), "y_pct": percent(last[1], plot_h), "color": series[0].color} if last else None


def _legend(series: Sequence[Series]) -> list[dict[str, Any]]:
    return [{"name": str(s.name), "color": s.color, "dashed": s.dashed} for s in series]
