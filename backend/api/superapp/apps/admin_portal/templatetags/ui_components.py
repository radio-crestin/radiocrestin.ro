"""`{% load ui_components %}`: small filters the base components use (themes/base/templates/ui/components/).

    {{ "Jane Diaz"|initials }}      JD   (avatar.html)
"""

from __future__ import annotations

from django import template

register = template.Library()


@register.filter
def initials(name: object, most: int = 2) -> str:
    """The first letters of the first and last word of a name ("Jane van Diaz" -> "JD"; an email's name part)."""
    words = str(name or "").split("@")[0].replace(".", " ").replace("_", " ").split()
    if not words:
        return ""
    picked = [words[0], words[-1]] if len(words) > 1 else words
    return "".join(word[0] for word in picked)[: int(most)].upper()
