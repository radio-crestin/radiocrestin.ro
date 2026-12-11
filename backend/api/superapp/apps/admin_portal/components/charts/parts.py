"""The parts of a whole that meter and donut charts draw: each with its label, value, share and colour token.

    parts([("Card", 640), ("SEPA", 220, "chart-3")], Format.currency("EUR"))
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.utils.translation import gettext as _

from .formats import Format, is_number
from .series import check_color, cycle_color

if TYPE_CHECKING:
    from collections.abc import Sequence

type Segment = tuple[Any, Any] | tuple[Any, Any, str]

PERCENT = Format.percent(decimals=1)


def parts(segments: Sequence[Segment], value_format: Format, *, most: int | None = None) -> list[dict[str, Any]]:
    """Each segment as {"label", "value", "text", "share", "share_text", "color"}; negative and missing values count
    as zero. With `most`, segments past it become one "Other" (a donut never has more than five slices)."""
    rows = []
    for index, segment in enumerate(segments):
        label, value, *rest = segment
        color = check_color(rest[0]) if rest and rest[0] else cycle_color(index)
        rows.append({"label": str(label), "value": max(float(value), 0.0) if is_number(value) else 0.0, "raw": value, "color": color})
    if most and len(rows) > most:
        rest = rows[most - 1 :]
        other = sum(r["value"] for r in rest)
        rows = [*rows[: most - 1], {"label": _("Other"), "value": other, "raw": other, "color": cycle_color(most - 1)}]
    total = sum(r["value"] for r in rows)
    for row in rows:
        row["share"] = row["value"] / total * 100 if total else 0.0
        row["share_text"] = PERCENT(row["share"])
        row["text"] = value_format(row["raw"] if is_number(row["raw"]) else None)
    return rows
