"""A record's status badge (DESIGN_SYSTEM.md §9 "Badge"): Unfold's `@display(label=...)` drawn as the theme's chip,
with an icon after the word when the admin asks for it.

`ui_status_icons` on a model admin: False (the default, Stripe's current look: the word alone), True (an icon by
tone: ✓ positive, × negative, ⏱ neutral, ! warning and urgent, i info), or {value: icon name or ""} to choose per
value on top of the tones (`{"refunded": "undo", "disputed": "alert"}`; "" for none). Used by the theme's list
(ui/table.py) and the record's header (ui/record.py).
"""

from __future__ import annotations

from typing import Any

from django.template.loader import render_to_string
from django.utils.safestring import SafeString, mark_safe
from unfold.utils import display_for_label

ICONS_BY_TONE = {"ok": "check", "bad": "x", "neutral": "clock", "warn": "alert", "urgent": "alert", "info": "info"}


def _parts(value: Any, label: Any) -> tuple[str, Any, str]:
    """(key, words, tone) of a status value: Unfold's (key, words) tuple or a plain key, its tone from the label map."""
    from superapp.apps.admin_portal.templatetags.ui import tone  # noqa: PLC0415

    key, words = (value[0], value[1]) if isinstance(value, tuple) and len(value) == 2 else (value, value)  # noqa: PLR2004
    kind = label.get(key, "") if isinstance(label, dict) else ""
    return str(key), words, tone(str(kind))


def icon_for(model_admin: Any, key: str, tone: str) -> str:
    wanted = getattr(model_admin, "ui_status_icons", False)
    if not wanted:
        return ""
    if isinstance(wanted, dict) and key in wanted:
        return str(wanted[key] or "")
    return ICONS_BY_TONE.get(tone, "")


def badge(model_admin: Any, value: Any, label: Any, empty: str = "") -> SafeString:
    """The badge of one status value: Unfold's label, or ours with its icon when the admin wants icons."""
    key, words, tone = _parts(value, label)
    icon = icon_for(model_admin, key, tone) if not isinstance(value, list) else ""
    if not icon:
        return display_for_label(value, empty, label)
    html = render_to_string("ui/components/badge.html", {"tone": tone, "text": words, "icon": icon})
    return mark_safe(html.strip())  # noqa: S308 - our template, which escapes the words
