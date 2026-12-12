"""Choices as cards: a title, a line of description, an icon and an amount per choice, the chosen card outlined in
the accent (2 px). One choice (RadioCards) or several (CheckboxCards); the inputs are real radios and checkboxes, so
arrows, Space and the form's own validation work as always. In a drawer or dialog a card with a description or an
amount looks like Stripe's (the "Add funds" dialog): the icon, the title with the amount at the right of its row,
the description under it, the radio out of sight (the outline says which one is chosen).

    plan = forms.ChoiceField(choices=PLANS, widget=RadioCards(
        descriptions={"basic": _("Up to 3 sites"), "pro": _("Unlimited sites, priority support")},
        icons={"basic": "home", "pro": "rocket"}, asides={"basic": "€9", "pro": "€29"}))
    channels = forms.MultipleChoiceField(choices=CHANNELS, widget=CheckboxCards(descriptions={...}))

A model choice's value is looked up by its own value or its text, so `descriptions={1: ...}` and `{"1": ...}` both
work.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from django import forms

from .base import merge_class


class ChoiceCardsMixin:
    template_name = "components/inputs/choice_cards.html"
    option_template_name = "components/inputs/choice_card_option.html"
    kind = "radio"

    def __init__(
        self,
        attrs: dict[str, Any] | None = None,
        choices: Any = (),
        *,
        descriptions: Mapping[Any, Any] | None = None,
        icons: Mapping[Any, str] | None = None,
        asides: Mapping[Any, Any] | None = None,
    ) -> None:
        self.descriptions = dict(descriptions or {})
        self.icons = dict(icons or {})
        self.asides = dict(asides or {})  # a short value at the right of the title ("MYR 0.00", "€29 / month")
        super().__init__(merge_class(attrs, "el-check" if self.kind == "checkbox" else "el-radio"), choices)  # type: ignore[call-arg]

    @staticmethod
    def _lookup(mapping: Mapping[Any, Any], value: Any) -> Any:
        key = getattr(value, "value", value)  # a ModelChoiceIteratorValue
        return mapping.get(key, mapping.get(str(key)))

    def create_option(self, name: str, value: Any, label: Any, selected: Any, index: int, subindex: int | None = None,
                      attrs: dict[str, Any] | None = None) -> dict[str, Any]:  # fmt: skip
        option: dict[str, Any] = super().create_option(name, value, label, selected, index, subindex, attrs)  # type: ignore[misc]
        option["description"] = self._lookup(self.descriptions, value)
        option["icon"] = self._lookup(self.icons, value)
        option["aside"] = self._lookup(self.asides, value)
        if option["description"] and option["attrs"].get("id"):
            option["attrs"]["aria-describedby"] = f"{option['attrs']['id']}_desc"
        return option

    def get_context(self, name: str, value: Any, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context: dict[str, Any] = super().get_context(name, value, attrs)  # type: ignore[misc]
        context["widget"]["kind"] = self.kind
        return context


class RadioCards(ChoiceCardsMixin, forms.RadioSelect):
    kind = "radio"


class CheckboxCards(ChoiceCardsMixin, forms.CheckboxSelectMultiple):
    kind = "checkbox"
