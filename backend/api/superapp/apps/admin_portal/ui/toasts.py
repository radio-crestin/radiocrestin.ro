"""A toast with its next step (ui/components/toast.html): a Django message
whose `extra_tags` carry one action link, e.g. "Approve and apply".

    messages.success(request, text, extra_tags=action_tags(_("Open it"), url))
"""

from __future__ import annotations

from typing import Any

PREFIX = "ui-action"
SEP = "\x1f"  # never in a label or a URL


def action_tags(label: str, url: str) -> str:
    return f"{PREFIX}{SEP}{label}{SEP}{url}"


def action_of(message: Any) -> dict[str, str] | None:
    """{"label", "url"} of a message made with action_tags, else None."""
    tags = str(getattr(message, "extra_tags", "") or "")
    if not tags.startswith(PREFIX + SEP):
        return None
    parts = tags.split(SEP)
    if len(parts) != 3 or not parts[2].startswith("/"):
        return None
    return {"label": parts[1], "url": parts[2]}
