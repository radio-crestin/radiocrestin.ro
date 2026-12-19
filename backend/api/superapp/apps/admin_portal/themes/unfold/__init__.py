"""Unfold's own look: Tailwind's gray and purple, the Inter font, rounded cards. Its tokens are in tokens.css, its
look in DESIGN_SYSTEM.md, the rules for writing pages in CLAUDE.md."""

from pathlib import Path

from django.utils.translation import gettext_lazy as _

from ..theme import Theme

INTER = "unfold/fonts/inter/"

THEME = Theme(
    name="unfold",
    folder=Path(__file__).resolve().parent,
    label=_("Unfold"),
    description=_("Unfold's default design: gray and purple, the Inter font, rounded cards."),
    accent="#9333EA",
    font_preloads=(f"{INTER}Inter-Regular.woff2", f"{INTER}Inter-SemiBold.woff2"),
    font_stylesheets=(f"{INTER}styles.css",),
    chart_series=(
        ("#9333EA", "#3B82F6", "#14B8A6", "#F59E0B", "#EF4444", "#22C55E"),
        ("#C084FC", "#60A5FA", "#2DD4BF", "#FBBF24", "#F87171", "#4ADE80"),
    ),
)
