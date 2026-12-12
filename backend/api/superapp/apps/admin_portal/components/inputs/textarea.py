"""A text area that grows with its text (up to a limit, then it scrolls) and counts characters against the field's
maximum ("120 / 500", turning red near the end).

    note = forms.CharField(max_length=500, widget=AutoTextarea())
    bio = forms.CharField(widget=AutoTextarea(max_length=280, rows=2))

The maximum is `max_length` or the field's own (a CharField puts it on the widget). Growing is CSS
(field-sizing: content) where the browser has it, the script elsewhere; the count is the script's, its start the
server's.
"""

from __future__ import annotations

from typing import Any

from django import forms

from .base import ThemedWidget, described_by


class AutoTextarea(ThemedWidget, forms.Textarea):
    css_class = "el-textarea el-autogrow"
    template_name = "components/inputs/textarea.html"

    def __init__(self, attrs: dict[str, Any] | None = None, *, max_length: int | None = None, rows: int = 3) -> None:
        self.max_length = max_length
        defaults: dict[str, Any] = {"rows": rows}
        if max_length:
            defaults["maxlength"] = max_length
        super().__init__({**defaults, **(attrs or {})})

    def extra_context(self, name: str, value: Any, attrs: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG002
        limit = attrs.get("maxlength") or self.max_length
        count_id = f"{attrs['id']}_count" if attrs.get("id") and limit else ""
        if count_id:
            described_by(attrs, count_id)
        return {"limit": int(limit) if limit else None, "count": len(str(value or "").replace("\r\n", "\n")), "count_id": count_id}
