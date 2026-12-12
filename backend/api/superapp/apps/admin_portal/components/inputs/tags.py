"""Tags: words as chips. Enter or a comma adds one, Backspace in the empty field removes the last, × removes any;
suggestions come up as you type (a native datalist). The form posts one comma-separated text, so without
JavaScript it is a plain text field of "urgent, vip".

    labels = TagsField(required=False, suggestions=("urgent", "finance", "vip"))   # cleaned: ["urgent", "vip"]
    labels = forms.CharField(widget=TagsInput(suggestions=SUGGESTED))              # cleaned: "urgent, vip"
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from .base import ThemedWidget


def split_tags(text: Any) -> list[str]:
    """The tags in a comma-separated text (or a list): trimmed, empty ones dropped, each once, in order."""
    parts = text if isinstance(text, list | tuple) else str(text or "").split(",")
    return list(dict.fromkeys(part.strip() for part in map(str, parts) if part.strip()))


class TagsInput(ThemedWidget, forms.TextInput):
    css_class = "el-control-input el-tags-raw"
    template_name = "components/inputs/tags.html"

    def __init__(self, attrs: dict[str, Any] | None = None, *, suggestions: Iterable[str] = ()) -> None:
        self.suggestions = tuple(str(s) for s in suggestions)
        super().__init__(attrs)

    def format_value(self, value: Any) -> str | None:
        if isinstance(value, list | tuple):
            return ", ".join(map(str, value))
        return super().format_value(value)

    def extra_context(self, name: str, value: Any, attrs: dict[str, Any]) -> dict[str, Any]:
        tags = split_tags(value)
        return {
            "tags": tags,
            "tags_json": json.dumps(tags, ensure_ascii=False),
            "suggestions": self.suggestions,
            "list_id": f"{attrs.get('id') or name}_suggestions",
            "texts": json.dumps({"remove": _("Remove %(tag)s")}, ensure_ascii=False),
        }


class TagsField(forms.CharField):
    """A list of tags (TagsInput), each at most `max_length` long, at most `max_tags` of them."""

    widget = TagsInput
    default_error_messages = {
        "too_many": gettext_lazy("At most %(limit)d tags."),
        "too_long": gettext_lazy("Each tag can be at most %(limit)d characters."),
    }

    def __init__(self, *, suggestions: Iterable[str] = (), max_tags: int | None = None, tag_max_length: int = 50,
                 **kwargs: Any) -> None:  # fmt: skip
        self.max_tags, self.tag_max_length = max_tags, tag_max_length
        kwargs.setdefault("widget", TagsInput(suggestions=suggestions))
        super().__init__(**kwargs)

    def to_python(self, value: Any) -> list[str]:  # type: ignore[override]
        return split_tags(value)

    def prepare_value(self, value: Any) -> Any:
        return ", ".join(value) if isinstance(value, list | tuple) else value

    def validate(self, value: list[str]) -> None:  # type: ignore[override]
        if self.required and not value:
            raise ValidationError(self.error_messages["required"], code="required")
        if self.max_tags is not None and len(value) > self.max_tags:
            raise ValidationError(self.error_messages["too_many"], code="too_many", params={"limit": self.max_tags})
        if any(len(tag) > self.tag_max_length for tag in value):
            raise ValidationError(self.error_messages["too_long"], code="too_long", params={"limit": self.tag_max_length})

    def run_validators(self, value: Any) -> None:
        for tag in value or ():
            super().run_validators(tag)

    def has_changed(self, initial: Any, data: Any) -> bool:
        return split_tags(initial) != split_tags(data)
