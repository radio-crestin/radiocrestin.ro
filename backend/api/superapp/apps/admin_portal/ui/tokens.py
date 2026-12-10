"""Unfold's colour scales, chosen so that Unfold's own markup lands on the
theme's tokens (frontend/css/tokens.css). Unfold doesn't swap its scale
in dark mode: its templates pick other steps (`bg-white dark:bg-base-900`,
`border-base-200 dark:border-base-800`), so the steps below are the
theme's light colours at the low end and its dark colours at the high
end. Text colours point straight at the semantic tokens, which switch with
the page's theme (Unfold passes `var()` through as it is)."""

from __future__ import annotations

from typing import Final

# Gray: the theme's neutrals (light: 50-700, dark: 800-950).
BASE: Final[dict[str, str]] = {
    "50": "#F6F8FA",  # --bg-sub: page panels, the sidebar
    "100": "#F0F2F5",  # hover, between --bg-sub and --border
    "200": "#EBEEF1",  # --border
    "300": "#D8DEE4",  # --border-strong
    "400": "#A3ACBA",  # icons (--neutral-dot)
    "500": "#687385",  # --text-3: subtle text
    "600": "#596171",  # --text-2
    "700": "#414552",  # --text-body
    "800": "#262A33",  # dark --border
    "900": "#111318",  # dark --bg
    "950": "#0B0D11",
}

# The brand. Unfold writes link text in primary-600 (light) and primary-500
# (dark), so those are the theme's --primary-text values that read at
# 4.5:1 on its panels; our buttons use --primary (#635BFF) itself.
PRIMARY: Final[dict[str, str]] = {
    "50": "#F1F0FF",  # --primary-soft
    "100": "#E6E4FF",
    "200": "#CFCCFF",
    "300": "#BDB8FF",  # dark --brand-fg
    "400": "#ABA6FF",  # dark --primary-text (links on dark)
    "500": "#7069FF",  # dark --primary-hover: Unfold's dark link colour
    "600": "#5851EA",  # --primary-text: Unfold's light link and accent colour
    "700": "#4F46D8",  # --brand-fg
    "800": "#4338C2",
    "900": "#3A33A8",
    "950": "#23214A",  # dark --primary-soft
}

FONT: Final[dict[str, str]] = {
    "subtle-light": "var(--text-3)",
    "subtle-dark": "var(--text-3)",
    "default-light": "var(--text-body)",
    "default-dark": "var(--text-body)",
    "important-light": "var(--text)",
    "important-dark": "var(--text)",
}

UNFOLD_COLORS: Final[dict[str, dict[str, str]]] = {"base": BASE, "primary": PRIMARY, "font": FONT}
# Buttons and inputs (rounded-default): the theme's 6 px.
BORDER_RADIUS: Final = "6px"
