"""Our stylesheet must have every class selector Unfold's shipped stylesheet
has: we replace that file, so a class Tailwind didn't build (a missed
@source, a class Unfold builds in Python) would silently lose its style."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

import unfold

UNFOLD_CSS: Final = Path(unfold.__file__).resolve().parent / "static/unfold/css/styles.css"
OUR_CSS: Final = Path(__file__).resolve().parents[2] / "static/admin_portal/theme/ui.css"
CLASS_SELECTOR: Final = re.compile(r"\.((?:\\.|-?[A-Za-z_])(?:\\.|[\w-])*)")


def selectors(css: str) -> set[str]:
    return set(CLASS_SELECTOR.findall(css))


def problems() -> list[str]:
    if not OUR_CSS.is_file():
        return [f"{OUR_CSS} is missing: run frontend/dist.sh."]
    missing = selectors(UNFOLD_CSS.read_text(encoding="utf-8")) - selectors(OUR_CSS.read_text(encoding="utf-8"))
    return [
        f"ui.css lacks .{name}, which Unfold's stylesheet has (an @source missing in entry.css?)"
        for name in sorted(missing)
    ]
