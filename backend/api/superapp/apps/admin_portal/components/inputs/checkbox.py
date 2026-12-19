"""A checkbox in the theme's look (16 px, the accent when ticked, the focus ring), optionally with its words beside
it, the whole row a click target.

    terms = forms.BooleanField(widget=CheckboxInput(text=_("Send a receipt to the customer")))
"""

from __future__ import annotations

from typing import Any

from django import forms

from .base import ThemedWidget


class CheckboxInput(ThemedWidget, forms.CheckboxInput):
    css_class = "el-check"
    template_name = "components/inputs/checkbox.html"

    def __init__(self, attrs: dict[str, Any] | None = None, check_test: Any = None, *, text: str | None = None) -> None:
        self.text = text
        super().__init__(attrs, check_test)

    def extra_context(self, name: str, value: Any, attrs: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG002
        return {"text": self.text}
