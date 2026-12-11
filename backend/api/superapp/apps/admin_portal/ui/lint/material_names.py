"""Every Material Symbols name that Unfold's templates and ours write has one
of our icons. The pages carry no icon font: material_icons.py
turns each `material-symbols-outlined` element into our SVG for its name,
and an unknown name would show as the info icon. Names written in the
templates (also `{% if %}` choices) are checked; names that come from
Python (sidebar items, actions) reach the same map at run time (the
middleware, or `{% icon %}`), and an unknown one is logged."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

import unfold

from superapp.apps.admin_portal.ui.material_icons import svg_for

UNFOLD_TEMPLATES: Final = Path(unfold.__file__).resolve().parent / "templates"
# Not resolved: in a checkout where admin_portal is a link (example/), resolving would leave the project.
SUPERAPP: Final = Path(__file__).absolute().parents[4]
# The element's content up to its end: names, maybe inside {% if %} choices.
CONTENT: Final = re.compile(r'material-symbols-outlined[^"]*"[^>]*>(.*?)</(?:span|div)>', re.S)
NAME: Final = re.compile(r"(?:^|%\}|\s)([a-z][a-z0-9_]*)(?=\s*(?:\{%|$))")


def names_in(text: str) -> set[str]:
    found = set()
    for content in CONTENT.findall(text):
        # A variable's value is mapped at run time (see above).
        written = re.sub(r"\{\{.*?\}\}", " ", content)
        found.update(NAME.findall(written.strip()))
    return found


def problems() -> list[str]:
    files = [*UNFOLD_TEMPLATES.rglob("*.html"), *SUPERAPP.rglob("*.html")]
    missing: dict[str, Path] = {}
    for path in files:
        if "node_modules" in path.parts or "e2e" in path.parts:
            continue
        for name in names_in(path.read_text(encoding="utf-8", errors="replace")):
            if svg_for(name) is None:
                missing.setdefault(name, path)
    return [
        f"{path}: the Material Symbols name {name!r} has no icon: add it to "
        "superapp/apps/admin_portal/ui/icons.py (MATERIAL, or a new path in PATHS)"
        for name, path in sorted(missing.items())
    ]
