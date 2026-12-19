"""The admin's themes (themes/README.md): how the whole admin looks, set once per project in its settings.

    SUPERAPP_THEME = "superapp.apps.admin_portal.themes.dashboard.THEME"   # the import path of a Theme: ours or
                                                                           # another mini app's; or a built-in's
                                                                           # name: "dashboard" (default), "unfold"
    SUPERAPP_THEME_ACCENT = "#0072E9"    # optional: the brand colour; default the theme's own

Nobody switches themes at runtime: the theme is part of the deployment. People still choose light, dark or system
mode for themselves (the account menu, ui/preferences.py).

    THEMES             the built-in themes by name
    PATHS              their import paths (what extend_superapp_settings writes into the settings)
    ALIASES            old names that still work (checks warn, admin_portal.W201)
    find(value)        the theme a name, a former name or an import path means, or why there is none
    active()           the project's theme (one that can't be found: the default; checks report it, E201)
    accent()           the project's brand colour (#RRGGBB)
    context(request)   {{ ui_theme }}, {{ ui_accent_css }} in every template (a context processor)
"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from django.conf import settings
from django.utils.module_loading import import_string

from . import colors
from .dashboard import THEME as DASHBOARD
from .theme import Theme
from .unfold import THEME as UNFOLD

if TYPE_CHECKING:
    from django.http import HttpRequest

THEMES: dict[str, Theme] = {theme.name: theme for theme in (DASHBOARD, UNFOLD)}
PATHS: dict[str, str] = {name: f"{__name__}.{name}.THEME" for name in THEMES}
DEFAULT = DASHBOARD.name
# A theme's former name: still set in projects' settings, it means the theme it became.
ALIASES: dict[str, str] = {"stripe": DASHBOARD.name}

__all__ = ["ALIASES", "DEFAULT", "PATHS", "THEMES", "Theme", "accent", "active", "context", "find"]


@lru_cache(maxsize=16)
def find(value: str) -> tuple[Theme | None, str]:
    """(the theme `value` means, "") or (None, why not): a built-in theme's name or former name, or the import path
    of a Theme (a module attribute: "superapp.apps.acme.theme.THEME")."""
    name = ALIASES.get(value, value)
    if name in THEMES:
        return THEMES[name], ""
    if "." not in name:
        return None, f"no built-in theme is called {name!r} (built-in: {', '.join(sorted(THEMES))})"
    try:
        found = import_string(name)
    except ImportError as error:
        return None, f"{name!r} can't be imported: {error}"
    if not isinstance(found, Theme):
        return None, f"{name!r} is a {type(found).__name__}, not a Theme (themes/theme.py)"
    if found.extends and found.extends not in THEMES:
        return None, f"{name!r} extends {found.extends!r}, which is no built-in theme"
    return found, ""


def active() -> Theme:
    theme, _why = find(getattr(settings, "SUPERAPP_THEME", DEFAULT))
    return theme or THEMES[DEFAULT]


def accent() -> str:
    value = getattr(settings, "SUPERAPP_THEME_ACCENT", "")
    return value.upper() if colors.is_hex(value) else active().accent


def context(request: HttpRequest) -> dict[str, object]:  # noqa: ARG001 - a context processor's signature
    theme, chosen = active(), accent()
    # Only a colour other than the theme's own needs CSS: the theme's tokens already carry that one.
    css = "" if chosen == theme.accent else colors.accent_css(chosen, theme.chart_series)
    return {"ui_theme": theme, "ui_accent_css": css}
