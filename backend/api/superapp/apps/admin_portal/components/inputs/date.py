"""A date, a time, a date and time: the browser's own fields (its calendar, its keyboard, the reader's date order),
in the theme's box. No script of their own, so they work in a drawer htmx swaps in (the admin's containers use them
in place of Django's calendar widgets, ui/containers.py).

    due = forms.DateField(widget=DateInput())
    opens = forms.TimeField(widget=TimeInput())
    ends = forms.SplitDateTimeField(widget=SplitDateTimeInput())

The value travels as ISO (2026-01-31, 09:30), whatever the language shows; the fields read it. A time keeps its
seconds when it has some (09:30:15), so saving an untouched form changes nothing.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from django import forms

from .base import ThemedWidget

ISO = "%Y-%m-%d"


class DateInput(ThemedWidget, forms.DateInput):
    input_type = "date"
    css_class = "el-input el-date"
    template_name = "components/inputs/date.html"

    def __init__(self, attrs: dict[str, Any] | None = None, format: str | None = None) -> None:  # noqa: A002
        super().__init__(attrs, format=format or ISO)


class TimeInput(ThemedWidget, forms.TimeInput):
    input_type = "time"
    css_class = "el-input el-date el-time"
    template_name = "components/inputs/date.html"

    def format_value(self, value: Any) -> str | None:
        if isinstance(value, dt.time | dt.datetime):
            return value.strftime("%H:%M:%S" if value.second else "%H:%M")
        return super().format_value(value)

    def get_context(self, name: str, value: Any, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = super().get_context(name, value, attrs)
        if isinstance(value, dt.time | dt.datetime) and value.second:
            context["widget"]["attrs"].setdefault("step", "1")  # the seconds stay editable
        return context


class SplitDateTimeInput(forms.SplitDateTimeWidget):
    """A date and a time side by side (forms.SplitDateTimeField, Django admin's default for a DateTimeField)."""

    template_name = "components/inputs/split_datetime.html"

    def __init__(self, attrs: dict[str, Any] | None = None) -> None:
        forms.MultiWidget.__init__(self, (DateInput(attrs), TimeInput(attrs)))
