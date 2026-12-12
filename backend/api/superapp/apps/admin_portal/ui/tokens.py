"""Unfold's colour scales, chosen so that Unfold's own markup lands on the
dashboard theme's tokens (themes/dashboard/tokens.css; the Unfold theme sets Unfold's own scales in
themes/unfold/tokens.css). Unfold doesn't swap its scale
in dark mode: its templates pick other steps (`bg-white dark:bg-base-900`,
`border-base-200 dark:border-base-800`), so the steps below are the
theme's light colours at the low end and its dark colours at the high
end. Text colours point straight at the semantic tokens, which switch with
the page's theme (Unfold passes `var()` through as it is)."""

from __future__ import annotations

from typing import Final

# Gray: the theme's neutrals (light: 50-700, Stripe's slate; dark: 800-950, zinc).
BASE: Final[dict[str, str]] = {
    "50": "#F4F7FA",  # --bg-sub: panels, hover, the search field
    "100": "#ECF1F6",  # hover on a panel
    "200": "#E1EAF3",  # --border
    "300": "#D4DEE9",  # --border-strong
    "400": "#95A4BA",  # icons (--border-hover)
    "500": "#50617A",  # --text-3: subtle text
    "600": "#3C4F69",  # --text-2
    "700": "#273951",  # --text-body
    "800": "#27272A",  # dark --border
    "900": "#111113",  # dark --bg
    "950": "#09090B",
}

# The accent (cobalt; themes/colors.py's accent_tokens("#314EF4") and its steps). Unfold writes link text in
# primary-600 (light) and primary-500 (dark): both read at 4.5:1 on the theme's panels.
PRIMARY: Final[dict[str, str]] = {
    "50": "#F3F7FF",  # --primary-soft
    "100": "#E3EBFF",  # --brand-bg
    "200": "#C8D7FD",  # --brand-border
    "300": "#AFC5FE",
    "400": "#7FA0FB",  # dark --primary-text (links on dark)
    "500": "#577DFB",  # Unfold's dark link colour
    "600": "#314EF4",  # --primary, --primary-text: Unfold's light link and accent colour
    "700": "#202AD4",  # --primary-pressed
    "800": "#30447D",  # dark --brand-border
    "900": "#1D2A56",  # dark --brand-bg
    "950": "#182448",  # dark --primary-soft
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
