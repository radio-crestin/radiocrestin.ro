"""Unfold's Material Symbols as our inline SVG icons: no icon font.

Unfold's templates write an icon as `<span class="material-symbols-outlined
…">name</span>` and let a 292 KB font turn the name into a glyph. This
middleware turns each such element of an HTML response (pages and htmx
fragments alike) into the same element holding our SVG for that name
(utilities/icons.py: PATHS, and MATERIAL for Unfold's names), sized 1em like
the glyph was, so no template is copied and the font is not needed for them. A
name we have no SVG for (a project's own sidebar icon, say) stays a glyph: the
page links Unfold's font, which the browser downloads only for such a glyph.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from superapp.apps.admin_portal.ui.icons import MATERIAL, PATHS

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.http import HttpRequest, HttpResponseBase


# The element, its attributes, the name (whitespace around it allowed), its end.
ELEMENT = re.compile(
    r'(<(span|div)\b[^>]*\bclass="[^"]*\bmaterial-symbols-outlined\b[^"]*"[^>]*>)' r"\s*([a-z0-9_]+)\s*(</\2>)"
)
# data-icon: the name, so js/components/a11y.js can name a control that is
# only this icon (the word the font's ligature used to be).
SVG = (
    '<svg class="el-msi" width="1em" height="1em" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true" focusable="false" data-icon="{}">{}</svg>'
)
_UNKNOWN: set[str] = set()  # names logged once


def svg_for(name: str) -> str | None:
    """Our SVG for a Material Symbols name (or one of ours), None if unknown."""
    ours = name if name in PATHS else MATERIAL.get(name)
    return SVG.format(name, PATHS[ours]) if ours else None


def _replace(match: re.Match[str]) -> str:
    name = match.group(3)
    svg = svg_for(name)
    if svg is None:
        # Not one of ours: the glyph stays as it is, drawn by Unfold's Material Symbols font (linked on every page;
        # the browser downloads it only when a page has such a glyph).
        if name not in _UNKNOWN:
            _UNKNOWN.add(name)
            logging.getLogger(__name__).debug("No SVG icon for the Material Symbols name %r: the font draws it.", name)
        return match.group(0)
    return f"{match.group(1)}{svg}{match.group(4)}"


def inline_icons(html: str) -> str:
    if "material-symbols-outlined" not in html:
        return html
    return ELEMENT.sub(_replace, html)


class MaterialIconsMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        response = self.get_response(request)
        if (
            getattr(response, "streaming", False)
            or not response.get("Content-Type", "").startswith("text/html")
            or response.get("Content-Encoding")
        ):
            return response
        content = response.content  # type: ignore[attr-defined]
        if b"material-symbols-outlined" not in content:
            return response
        charset = response.charset
        try:
            html = content.decode(charset)
        except UnicodeDecodeError:  # not text after all: leave it as it is
            return response
        response.content = inline_icons(html).encode(charset)  # type: ignore[attr-defined]
        if response.has_header("Content-Length"):
            response["Content-Length"] = str(len(response.content))  # type: ignore[attr-defined]
        return response
