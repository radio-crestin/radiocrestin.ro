"""The default favicon: when the project names none (Unfold's SITE_FAVICONS), every page links
the site's mark, the sidebar's switcher drawn as an SVG: a rounded tile in the accent (SUPERAPP_THEME_ACCENT, else the
theme's) with the site's symbol (SITE_SYMBOL) in the accent's label colour. Browsers then stop asking for
/favicon.ico (a 404 in every audit).

    default_favicons()   the <link> entries each_context adds when the project has none
    favicon_view         GET <admin>/ui/favicon.svg: the mark, cached a day (public: nothing of anybody's in it)
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.http import HttpResponse
from django.urls import NoReverseMatch, reverse
from django.utils.cache import patch_cache_control
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_GET

from ..themes import accent, colors
from .icons import PATHS

if TYPE_CHECKING:
    from django.http import HttpRequest

MAX_AGE = 24 * 60 * 60
DEFAULT_SYMBOL = "settings"


def _symbol_path(name: str) -> str:
    from ..templatetags.ui import icon_name  # noqa: PLC0415

    return PATHS[icon_name(name) or icon_name(DEFAULT_SYMBOL) or "info"]


def favicon_svg(symbol: str = DEFAULT_SYMBOL, brand: str | None = None) -> str:
    """The mark: a 32 px tile in the accent with the symbol (24 px glyphs drawn at 20) in the label colour."""
    tokens = colors.accent_tokens(brand or accent())["light"]
    return format_html(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="{}"/>'
        '<g transform="translate(6 6) scale(0.8333)" fill="none" stroke="{}" stroke-width="2.2" '
        'stroke-linecap="round" stroke-linejoin="round">{}</g></svg>',
        tokens["primary"],
        tokens["on-primary"],
        mark_safe(_symbol_path(symbol)),  # noqa: S308 - our own constant SVG paths
    )


def _site_symbol(request: HttpRequest) -> str:
    from ..sites import superapp_admin_site as site  # noqa: PLC0415

    value = site._get_value(site._get_config("SITE_SYMBOL", request), request)  # noqa: SLF001 - Unfold's own reading
    return str(value or DEFAULT_SYMBOL)


@require_GET
def favicon_view(request: HttpRequest) -> HttpResponse:
    response = HttpResponse(favicon_svg(_site_symbol(request)), content_type="image/svg+xml")
    patch_cache_control(response, public=True, max_age=MAX_AGE)
    return response


def default_favicons() -> list[dict[str, Any]]:
    try:
        href = reverse("admin:ui_favicon")
    except NoReverseMatch:
        return []
    return [{"rel": "icon", "type": "image/svg+xml", "href": href}]
