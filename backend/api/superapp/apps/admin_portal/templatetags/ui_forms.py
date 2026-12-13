"""The field anatomy of the containers' forms (themes/base/templates/ui/forms/; ui/containers.py; DESIGN_SYSTEM.md §11).

    {% load ui_forms %}
    {{ field|ui_widget }}       the widget, with aria-describedby (its help, its error) and aria-invalid
    {% if field|ui_checkbox %}  a single checkbox: the box before its label
    {{ inline|ui_summary_json }}  an inline's summary fields, for the drawer's rows (container_inlines.js)
"""

from __future__ import annotations

import json
from typing import Any

from django import forms, template

register = template.Library()


@register.filter
def ui_widget(bound: Any) -> Any:
    """The field's widget, described by its help text and its error, invalid while it has one."""
    attrs: dict[str, str] = {}
    described = []
    if bound.help_text:
        described.append(f"{bound.auto_id}_helptext")
    if bound.errors:
        described.append(f"{bound.auto_id}_error")
        attrs["aria-invalid"] = "true"
    if described and bound.auto_id:
        attrs["aria-describedby"] = " ".join(described)
    return bound.as_widget(attrs=attrs)


@register.filter
def ui_checkbox(bound: Any) -> bool:
    """A single yes/no box (its label goes after it)."""
    return isinstance(getattr(bound.field, "widget", None), forms.CheckboxInput)


@register.filter
def ui_summary_json(inline: Any) -> str:
    """An inline's summary fields as JSON for its rows (attribute-escaped by the template)."""
    return json.dumps(inline.summary)
