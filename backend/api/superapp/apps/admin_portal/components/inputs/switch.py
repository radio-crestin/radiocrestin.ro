"""An on/off switch: a real checkbox with role="switch". For settings that apply at once; a choice saved with the
form's button is a CheckboxInput.

    notify = forms.BooleanField(required=False, widget=SwitchInput())
    notify = forms.BooleanField(required=False, widget=SwitchInput(text=_("Email me when a payout fails")))
"""

from __future__ import annotations

from typing import Any

from django import forms

from .base import ThemedWidget


class SwitchInput(ThemedWidget, forms.CheckboxInput):
    css_class = "el-toggle"
    template_name = "components/inputs/switch.html"

    def __init__(self, attrs: dict[str, Any] | None = None, check_test: Any = None, *, text: str | None = None) -> None:
        self.text = text
        super().__init__({"role": "switch", **(attrs or {})}, check_test)

    def extra_context(self, name: str, value: Any, attrs: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG002
        return {"text": self.text}
