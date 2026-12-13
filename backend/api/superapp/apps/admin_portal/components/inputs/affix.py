"""A text input with words or an icon fixed inside it: before ("€", "https://") or after ("%", "kg").

    website = forms.URLField(widget=AffixInput(prefix="https://"))
    weight = forms.DecimalField(widget=AffixInput(suffix="kg"))
    reference = forms.CharField(widget=AffixInput(icon="tag"))

The affixes are part of the label's meaning, so screen readers hear them too (aria-describedby); they never get
into the value.
"""

from __future__ import annotations

from typing import Any

from django import forms

from .base import ThemedWidget, described_by


class AffixMixin(ThemedWidget):
    css_class = "el-control-input"
    template_name = "components/inputs/affix.html"
    align: str = ""  # "end": the value on the right (amounts)

    def __init__(
        self,
        attrs: dict[str, Any] | None = None,
        *,
        prefix: str | None = None,
        suffix: str | None = None,
        icon: str | None = None,
        **kwargs: Any,
    ) -> None:
        self.prefix, self.suffix, self.icon = prefix, suffix, icon
        super().__init__(attrs, **kwargs)

    def extra_context(self, name: str, value: Any, attrs: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG002
        field_id = attrs.get("id") or ""
        prefix_id = f"{field_id}_prefix" if field_id and self.prefix else ""
        suffix_id = f"{field_id}_suffix" if field_id and self.suffix else ""
        described_by(attrs, prefix_id, suffix_id)
        return {"prefix": self.prefix, "suffix": self.suffix, "icon": self.icon, "align": self.align,
                "prefix_id": prefix_id, "suffix_id": suffix_id}  # fmt: skip


class AffixInput(AffixMixin, forms.TextInput):
    pass
