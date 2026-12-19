"""Template filters for the admin's layout (the themes' template_overrides/)."""

from __future__ import annotations

from typing import Any

from django import template
from django.db.models import Model

register = template.Library()


@register.filter
def crumbs(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Unfold's header parts without a crumb that only repeats the next one
    ("Orders > Orders": an app named like its one model). A crumb that
    is an object (a group, a record) keeps its name exactly as entered
    ("office-pcs", never "Office-pcs"): `as_entered`; labels get a capital."""
    kept: list[dict[str, Any]] = []
    for given in parts:
        part = {**given, "as_entered": bool(given.get("as_entered")) or isinstance(given["title"], Model)}
        if kept and str(kept[-1]["title"]).casefold() == str(part["title"]).casefold():
            kept[-1] = part  # the more specific link
        else:
            kept.append(part)
    return kept
