"""A colour: ready-made swatches, the browser's own picker for any other, and the hex code as text (#RRGGBB).

    accent = ColorField(required=False)                        # cleaned: "#314EF4" (upper case)
    accent = ColorField(widget=ColorInput(presets=(("Ocean", "#0072E9"), ("Forest", "#217005"))))

Swatches show their colour through the script (CSSOM, no inline style); without it the hex field and the native
picker work on their own. ColorField checks the value is #RRGGBB.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from django import forms
from django.core.validators import RegexValidator
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.themes.colors import HEX, PRESETS

from .base import ThemedWidget


class ColorInput(ThemedWidget, forms.TextInput):
    css_class = "el-control-input el-mono"
    template_name = "components/inputs/color.html"

    def __init__(self, attrs: dict[str, Any] | None = None, *, presets: Iterable[tuple[str, str]] = PRESETS) -> None:
        self.presets = tuple((str(name), value.upper()) for name, value in presets if HEX.match(value))
        defaults = {"maxlength": "7", "spellcheck": "false", "autocomplete": "off", "placeholder": "#RRGGBB"}
        super().__init__({**defaults, **(attrs or {})})

    def extra_context(self, name: str, value: Any, attrs: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG002
        current = str(value or "").upper()
        return {
            "presets": [{"name": label, "value": hex_value, "on": hex_value == current} for label, hex_value in self.presets],
            "current": current if HEX.match(current) else "",
        }


class ColorField(forms.CharField):
    widget = ColorInput
    default_validators = [RegexValidator(HEX, _("Enter a colour as # and six hex digits, like #314EF4."))]

    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("max_length", 7)
        super().__init__(**kwargs)

    def to_python(self, value: Any) -> str:
        text = super().to_python(value).strip()
        if text and not text.startswith("#"):
            text = f"#{text}"
        return text.upper()
