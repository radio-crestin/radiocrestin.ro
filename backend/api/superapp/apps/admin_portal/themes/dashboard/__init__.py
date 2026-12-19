"""The dashboard theme: slate neutrals (zinc in dark mode) with a cobalt accent, the system font, quiet surfaces and dense data.
Its tokens are in tokens.css, its look and copy rules in DESIGN_SYSTEM.md, the rules for writing pages in CLAUDE.md."""

from pathlib import Path

from django.utils.translation import gettext_lazy as _

from ..theme import Theme

THEME = Theme(
    name="dashboard",
    folder=Path(__file__).resolve().parent,
    label=_("Dashboard"),
    description=_("Slate and cobalt, the system font, quiet surfaces and dense tables."),
    accent="#314EF4",
    chart_series=(
        ("#314EF4", "#00A1C2", "#ED6804", "#B3063D", "#3DA00B", "#0055BC"),
        ("#4C71FB", "#22C7E0", "#F7870F", "#FA4A67", "#58BA27", "#3BABFD"),
    ),
)
