"""A segmented control: a few exclusive choices as a pill track with a white thumb that slides to the chosen one
(DESIGN_SYSTEM.md §9). Real radios underneath (arrows move, the form posts the value); the thumb is CSS only.
For two to six short choices; more, or long ones: RadioCards or a select.

    interval = forms.ChoiceField(choices=[("day", _("Daily")), ("week", _("Weekly")), ("month", _("Monthly"))],
                                 widget=SegmentedControl())
"""

from __future__ import annotations

from typing import Any

from django import forms

from .base import merge_class


class SegmentedControl(forms.RadioSelect):
    template_name = "components/inputs/segmented.html"
    option_template_name = "components/inputs/segmented_option.html"

    def __init__(self, attrs: dict[str, Any] | None = None, choices: Any = (), *, mono: bool = False) -> None:
        self.mono = mono
        super().__init__(merge_class(attrs, "el-sr"), choices)

    def get_context(self, name: str, value: Any, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = super().get_context(name, value, attrs)
        context["widget"]["mono"] = self.mono
        return context
