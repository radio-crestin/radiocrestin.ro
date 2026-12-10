"""Structured inputs for JSON- and list-shaped fields (README.md "Structured input").

The field stays an ordinary textarea: it is what the form submits and what shows without JavaScript. The theme's
script (frontend/js/components/structured_input.js, in ui.js: no script of the widget's own, no inline script)
builds an editor next to it from the data the widget puts in the container's `data-structured` attribute: a list
with add / remove rows, or a name / value table. A "Form / JSON" (or "Form / Text") switch shows the textarea again
for direct editing. Every change is written back into the textarea, so the server gets exactly what it would get
from the textarea and validates it as before.

    widget = StructuredInput(kind="list", value_format="lines")   # one item per line
    widget = StructuredInput(kind="list")                         # a JSON array of strings
    widget = StructuredInput(kind="map")                          # a JSON object of strings
    widget = StructuredInput(kind="json")                         # any JSON, checked as you type

`value_format`: "json" (the textarea holds JSON), "lines" (one item per line) or "comma" (items separated by
commas). `options`: {"multiline": True} (list items as small text areas), {"label": "Recipient"} (each item's
name for screen readers).

The data goes in an attribute, not a <script> data block: htmx drops <script> elements from HTML it swaps in (the
theme's edit cards), attributes stay.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from django import forms
from django.core.serializers.json import DjangoJSONEncoder
from django.utils.translation import gettext as _

Kind = Literal["list", "map", "json"]
ValueFormat = Literal["json", "lines", "comma"]
KINDS = ("list", "map", "json")
FORMATS = ("json", "lines", "comma")


def texts() -> dict[str, str]:
    """The editor's words, translated here (the script has none of its own)."""
    return {
        "form": _("Form"),
        "json": _("JSON"),
        "text": _("Text"),
        "add": _("Add"),
        "remove": _("Remove"),
        "key": _("Name"),
        "value": _("Value"),
        "empty_list": _("Nothing yet."),
        "invalid_json": _("This is not valid JSON: %(error)s"),
        "fix_json_first": _("Fix the JSON first, then switch back to the form."),
        "how": _("How to edit"),
    }


class StructuredInput(forms.Textarea):
    template_name = "ui/widgets/structured_input.html"

    def __init__(
        self,
        *,
        kind: Kind,
        value_format: ValueFormat = "json",
        options: dict[str, Any] | None = None,
        attrs: dict[str, Any] | None = None,
    ) -> None:
        if kind not in KINDS:
            msg = f"StructuredInput kind must be one of {KINDS}, not {kind!r}."
            raise ValueError(msg)
        if value_format not in FORMATS:
            msg = f"StructuredInput value_format must be one of {FORMATS}, not {value_format!r}."
            raise ValueError(msg)
        if kind != "list" and value_format != "json":
            msg = "Only a list can be kept as lines or comma-separated text; a map or JSON is JSON."
            raise ValueError(msg)
        merged = {"rows": 6, "spellcheck": "false", "class": "el-textarea el-si-text"}
        merged.update(attrs or {})
        super().__init__(attrs=merged)
        self.kind = kind
        self.value_format = value_format
        self.options = dict(options or {})

    def format_value(self, value: Any) -> str | None:
        """JSON pretty-printed (easier to read and to edit as JSON); a list as lines or commas."""
        if value in (None, ""):
            return super().format_value(value)  # type: ignore[no-any-return]
        if self.value_format != "json":
            if isinstance(value, list | tuple):
                return ("\n" if self.value_format == "lines" else ", ").join(str(item) for item in value)
            return super().format_value(value)  # type: ignore[no-any-return]
        parsed = value
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except ValueError:
                return value  # what the person typed: shown again with the form's error
        return json.dumps(parsed, indent=2, ensure_ascii=False, cls=DjangoJSONEncoder)

    def get_context(self, name: str, value: Any, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context: dict[str, Any] = super().get_context(name, value, attrs)
        context["widget"]["structured_json"] = json.dumps(
            {"kind": self.kind, "format": self.value_format, "options": self.options, "texts": texts()},
            cls=DjangoJSONEncoder,
        )
        return context
