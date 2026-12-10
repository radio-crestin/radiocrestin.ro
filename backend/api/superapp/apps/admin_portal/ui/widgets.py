"""Form widgets of the theme (README.md "Combo").

Combo / ComboMultiple / ComboNullBoolean: the searchable selector for
choice, foreign-key, many-to-many and yes/no/unknown fields. They render a
plain <select> styled as the theme's selector box (el-select),
which js/components/combo.js turns into the button with its searchable list;
the select keeps the value, so the form posts as always and works without
JavaScript. SuperAppModelAdmin uses them for every such field
(ui/admin.py UIComboMixin); forms of our own pages use them directly:

    site = forms.ModelChoiceField(queryset=..., widget=Combo())

An option's second line in the list: a `data-sub` attribute on the option.
An option's mark (a label colour, an icon): `option_attrs`, called with each option's value (a model
choice's value has `.instance`), returns its attributes:

    group = forms.ModelChoiceField(queryset=..., widget=Combo(
        option_attrs=lambda v: {"data-color": v.instance.label_color}))
    kind = forms.ChoiceField(choices=..., widget=Combo(
        option_attrs=lambda v: {"data-icon": {"laptop": "laptop"}.get(v, "monitor")}))"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

from django import forms

TEMPLATE = "ui/widgets/combo.html"


class _ComboMixin:
    def __init__(
        self,
        attrs: dict[str, Any] | None = None,
        *args: Any,
        option_attrs: Callable[[Any], dict[str, str]] | None = None,
        **kwargs: Any,
    ) -> None:
        attrs = {**(attrs or {})}
        attrs["class"] = " ".join(filter(None, ["el-select", attrs.get("class", "")]))
        self.option_attrs = option_attrs
        super().__init__(attrs, *args, **kwargs)  # type: ignore[call-arg]

    def create_option(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        option: dict[str, Any] = super().create_option(*args, **kwargs)  # type: ignore[misc]
        if self.option_attrs is not None and option["value"] not in ("", None):
            option["attrs"].update(self.option_attrs(option["value"]))
        return option


class Combo(_ComboMixin, forms.Select):
    """One value, searchable."""

    template_name = TEMPLATE


class ComboMultiple(_ComboMixin, forms.SelectMultiple):
    """Several values, searchable; the list stays open while you tick."""

    template_name = TEMPLATE


class ComboNullBoolean(_ComboMixin, forms.NullBooleanSelect):
    """Yes / No / Unknown."""

    template_name = TEMPLATE
