"""What a theme is: a name, its tokens and where its files are; the project picks one by name or by its import path.

A theme changes how the admin looks, never what it does: every theme draws the same templates and components
(themes/base/), so a page written for one works in every other. Tokens (colours, type, shape, layout, motion) carry
the difference; a theme's own templates, stylesheets or scripts may change a component further (themes/README.md).

The built-in themes (themes/dashboard/, themes/unfold/) have their tokens compiled into ui.css. A theme in another
mini app builds on one of them (`extends`): its tokens are that theme's, changed by its own `stylesheets`, and its
`folder` holds the templates it changes (themes/README.md "A theme in your own mini app").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Theme:
    name: str  # its key; a built-in theme's is also <html data-theme> and its folder under themes/
    label: str  # shown in the theme pickers
    description: str
    accent: str  # the brand colour (#RRGGBB) when nobody chose one (themes/colors.py derives the rest)
    # Fonts the page preloads (static paths): only those its first paint uses. A theme on the system font has none.
    font_preloads: tuple[str, ...] = field(default=())
    # Stylesheets with @font-face rules the theme's font stack names (static paths); fonts download only when used.
    font_stylesheets: tuple[str, ...] = field(default=())
    # Its chart-1 ... chart-6, light and dark, as in its tokens.css (a test holds them equal): a brand colour's series
    # takes chart-1, and a series of these too close to it swaps to the theme's own chart-1 (colors.series_swap).
    chart_series: tuple[tuple[str, ...], tuple[str, ...]] = field(default=((), ()))
    # Where its templates/ and template_overrides/ are (only what differs from what it builds on); None: none.
    folder: Path | None = None
    # A theme in another mini app: the built-in theme it builds on ("dashboard", "unfold"), whose tokens, templates
    # and fonts it starts from. "" for a built-in theme.
    extends: str = ""
    # Static files the page loads after ours: stylesheets (its tokens, scoped to `:root[data-theme]` and
    # `:root[data-theme].dark`) and scripts (deferred, before Alpine starts).
    stylesheets: tuple[str, ...] = field(default=())
    scripts: tuple[str, ...] = field(default=())

    @property
    def tokens(self) -> str:
        """<html data-theme>: the built-in theme whose compiled tokens the page starts from."""
        return self.extends or self.name

    def __str__(self) -> str:
        return str(self.label)
