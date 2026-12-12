"""A one-time code: one box per character. Typing moves on, Backspace goes back, a pasted (or autofilled) code
fills every box; the form posts it as one text. Without JavaScript it is one plain field.

    code = forms.CharField(min_length=6, max_length=6, widget=OTPInput(length=6))
    code = forms.CharField(widget=OTPInput(length=8, numeric=False))     # letters too
"""

from __future__ import annotations

from typing import Any

from django import forms
from django.utils.translation import gettext as _

from .base import ThemedWidget


class OTPInput(ThemedWidget, forms.TextInput):
    css_class = "el-input el-otp-raw el-mono"
    template_name = "components/inputs/otp.html"

    def __init__(self, attrs: dict[str, Any] | None = None, *, length: int = 6, numeric: bool = True) -> None:
        self.length, self.numeric = length, numeric
        defaults = {
            "maxlength": str(length),
            "autocomplete": "one-time-code",
            "inputmode": "numeric" if numeric else "text",
            "spellcheck": "false",
        }
        if numeric:
            defaults["pattern"] = f"[0-9]{{{length}}}"
        super().__init__({**defaults, **(attrs or {})})

    def extra_context(self, name: str, value: Any, attrs: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG002
        chars = list(str(value or "")[: self.length])
        boxes = [
            {"index": i, "char": chars[i] if i < len(chars) else "", "label": _("Character %(n)d of %(total)d") % {"n": i + 1, "total": self.length}}
            for i in range(self.length)
        ]
        return {"boxes": boxes, "numeric": self.numeric, "length": self.length}
