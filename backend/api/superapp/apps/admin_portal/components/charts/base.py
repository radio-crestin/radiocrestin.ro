"""What every chart shares: it renders itself through its template (so Django escapes every word in it), and the
x/y charts (line, area, bar) share their axes, tooltip data, summary and data table.

    {{ chart }}                        Chart.__html__ -> render_to_string("components/charts/<name>.html")
    {% load ui_charts %}{% chart obj %}
"""

from __future__ import annotations

import json
import secrets
from typing import TYPE_CHECKING, Any, ClassVar, Final

from django.template.loader import render_to_string
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from .formats import Format
from .labels import XFormat, x_label
from .scale import VIEW_W, Scale, label_indexes, nice_ticks, pct, percent

if TYPE_CHECKING:
    from collections.abc import Sequence

    from django.utils.safestring import SafeString

    from .series import Series

AXIS_ROW: Final = 24  # the x labels' row under the plot, with its gap
PAD_TOP: Final = 8  # room for the top tick's label
PAD_BOTTOM: Final = 2  # the zero line stays in view
ENDS_TOP: Final = 22  # y_axis="ends": the top label sits above the highest tick
CHAR_W: Final = 7  # an axis label's character, about, at 12 px


def new_id() -> str:
    """A page-unique id for a chart's SVG references (clip paths, gradients) and its labels."""
    return f"ch{secrets.token_hex(4)}"


class Chart:
    """A component drawn by its template: `{{ chart }}` in any template."""

    template_name: ClassVar[str]

    def get_context(self) -> dict[str, Any]:
        return {"chart": self}

    def render(self) -> SafeString:
        return render_to_string(self.template_name, self.get_context())

    def __html__(self) -> str:
        return self.render()

    def __str__(self) -> str:
        return self.render()


def y_axis(
    values: Sequence[float], fmt: Format, plot_h: int, *, top: int = PAD_TOP
) -> tuple[Scale, list[dict[str, Any]], int]:
    """The scale over `values` (zero included), its ticks as {"y", "pct", "label"} (y in pixels, and in percent of the
    plot's height: a plot that stretches keeps its labels in place) and the axis' width in pixels. `top`: the room
    above the highest tick (a label written above it needs more)."""
    ticks = nice_ticks(min(values, default=0.0), max(values, default=0.0), count=4 if plot_h >= 120 else 2)
    scale = Scale(ticks, top=top, bottom=plot_h - PAD_BOTTOM)
    labelled = [{"y": scale.y(tick), "pct": percent(scale.y(tick), plot_h), "label": fmt.short(tick)} for tick in ticks]
    width = max((len(t["label"]) for t in labelled), default=1) * CHAR_W + 10
    return scale, labelled, width


def x_axis(
    names: Sequence[str], positions: Sequence[float], *, ends: bool, chosen: Sequence[int] = ()
) -> list[dict[str, Any]]:
    """The x labels: the ends and a few between (the middle ones hide when the chart is narrow), or the `chosen`
    points' (all shown: the chart chose ones that fit; the first and last point's start and end at the plot's edges,
    inside it). `ends`: the first and last label align with the plot's edges (a line's first and last point sit
    there)."""
    indexes = [index for index in chosen if 0 <= index < len(names)] or label_indexes(len(names))
    last = len(names) - 1
    labels = []
    for index in indexes:
        anchor, x = "middle", positions[index]
        if (ends or chosen) and last > 0 and index in (0, last):
            anchor = "start" if index == 0 else "end"
            if chosen:
                x = 0.0 if index == 0 else VIEW_W
        middle = not chosen and index not in (indexes[0], indexes[-1])
        labels.append({"pct": pct(x), "text": names[index], "anchor": anchor, "middle": middle})
    return labels


def summary(kind: str, series: Sequence[Series], names: Sequence[str], fmt: Format) -> str:
    """A sentence a screen reader says for the chart: what, how many points, from when to when, low and high."""
    shown = [s for s in series if not s.empty]
    values = [y for s in shown for y in s.ys if y is not None]
    if not values or not names:
        return _("%(kind)s: no data for this period.") % {"kind": kind}
    count = len(names)
    return ngettext(
        "%(kind)s of %(series)s: %(count)s point, %(first)s, lowest %(low)s, highest %(high)s.",
        "%(kind)s of %(series)s: %(count)s points from %(first)s to %(last)s, lowest %(low)s, highest %(high)s.",
        count,
    ) % {
        "kind": kind,
        "series": ", ".join(str(s.name) for s in shown),
        "count": count,
        "first": names[0],
        "last": names[-1],
        "low": fmt(min(values)),
        "high": fmt(max(values)),
    }


def table(head: str, series: Sequence[Series], names: Sequence[str], fmt: Format) -> dict[str, Any]:
    """The chart's numbers as a table, for screen readers (and anyone reading the page without styles)."""
    columns = [s.ys for s in series]
    rows = [
        {"x": name, "values": [fmt(col[i]) if i < len(col) else fmt(None) for col in columns]}
        for i, name in enumerate(names)
    ]
    return {"head": [head, *(str(s.name) for s in series)], "rows": rows}


def tooltip_data(
    kind: str, names: Sequence[str], series: Sequence[Series], fmt: Format, rows: Sequence[Sequence[float | None]]
) -> str:
    """What elChart (js/components/charts/chart.js) shows on hover, as JSON for a data attribute: the tooltip's
    header per point, each series' formatted values and its dot's row (`y`, pixels), the total when several
    series add up. Every text is formatted here, in the reader's language."""
    adding = [s for s in series if not s.dashed]
    totals = None
    if len(adding) > 1:
        totals = []
        for i in range(len(names)):
            present = [s.ys[i] for s in adding if i < len(s.ys) and s.ys[i] is not None]
            totals.append(fmt(sum(present)) if present else fmt(None))
    data = {
        "kind": kind,
        "n": len(names),
        "x": list(names),
        "series": [
            {
                "name": str(s.name),
                "color": s.color,
                "dashed": s.dashed,
                "v": [fmt(s.ys[i]) if i < len(s.ys) else fmt(None) for i in range(len(names))],
                "y": list(rows[k]),
            }
            for k, s in enumerate(series)
        ],
        "total": totals,
        "totalLabel": _("Total"),
    }
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def x_names(xs: Sequence[Any], how: XFormat, *, short: bool) -> list[str]:
    return [x_label(x, how, short=short) for x in xs]
