"""Pictures in the admin's lists and record pages, drawn with the theme's utility classes (no style attribute).

`picture_name(url, text)`: a 32 px picture and the name beside it, for a list's first cell (rows stay 44 px tall); a
grey tile with an icon when there is no picture, so the names stay aligned. `picture(url)`: a larger one for a
record page's module.
"""
from django.utils.html import format_html

from superapp.apps.admin_portal.templatetags.ui import icon

THUMB = 'h-8 w-8 shrink-0 rounded-control object-cover'
ROUND_THUMB = 'h-8 w-8 shrink-0 rounded-full object-cover'
EMPTY_THUMB = 'inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-control bg-bg-sub text-text-3'
LARGE = 'block w-full max-w-xl rounded-card bg-bg-sub object-cover'


def thumb(url, *, round=False, placeholder='disc'):
    """The 32 px picture alone (decorative: the name is next to it)."""
    if not url:
        return format_html('<span class="{}" aria-hidden="true">{}</span>', EMPTY_THUMB, icon(placeholder, size=16))
    return format_html('<img class="{}" src="{}" alt="" loading="lazy" decoding="async">',
                       ROUND_THUMB if round else THUMB, url)


def picture_name(url, text, *, round=False, placeholder='disc'):
    """A list's first cell: the picture, then the name (cut with "…" when long)."""
    return format_html(
        '<span class="inline-flex max-w-full items-center gap-3">{}<span class="min-w-0 truncate">{}</span></span>',
        thumb(url, round=round, placeholder=placeholder), text,
    )


def picture(url, alt=''):
    """A record page's picture, as wide as its module allows."""
    if not url:
        return ''
    return format_html('<img class="{}" src="{}" alt="{}" loading="lazy" decoding="async">', LARGE, url, alt)
