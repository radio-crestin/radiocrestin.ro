"""A select in the theme's box. A short list stays the browser's own (on a phone, its wheel); a long one, from
SEARCH_FROM options, becomes the theme's searchable selector (js/components/combo.js: type to narrow, arrows, Enter),
as ModelAdmin fields do. search=True or False decides instead.

    country = forms.ChoiceField(choices=COUNTRIES, widget=SelectInput())               # 200 options: searchable
    plan = forms.ChoiceField(choices=PLANS, widget=SelectInput())                      # 3 options: native
    customer = forms.ModelChoiceField(queryset=Customer.objects.all(), widget=ComboSelect())

ComboSelect and ComboSelectMultiple are the theme's searchable selector (ui.widgets.Combo, ComboMultiple) under
this package's names: always searchable, for one value or several.
"""

from __future__ import annotations

from typing import Any

from django import forms

from superapp.apps.admin_portal.ui.widgets import Combo as ComboSelect
from superapp.apps.admin_portal.ui.widgets import ComboMultiple as ComboSelectMultiple

from .base import ThemedWidget

__all__ = ["SEARCH_FROM", "ComboSelect", "ComboSelectMultiple", "SelectInput"]

SEARCH_FROM = 12


def option_count(optgroups: list[tuple[Any, list[Any], int]]) -> int:
    return sum(len(options) for _group, options, _index in optgroups)


class SelectInput(ThemedWidget, forms.Select):
    css_class = "el-native-select"
    template_name = "components/inputs/select.html"

    def __init__(self, attrs: dict[str, Any] | None = None, choices: Any = (), *, search: bool | None = None) -> None:
        self.search = search
        super().__init__(attrs, choices)

    def get_context(self, name: str, value: Any, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = super().get_context(name, value, attrs)
        widget = context["widget"]
        searchable = self.search if self.search is not None else option_count(widget["optgroups"]) >= SEARCH_FROM
        widget["search"] = searchable
        if searchable:
            # The searchable selector's box without JavaScript (ui/widgets/combo.html), the combo over it with.
            classes = widget["attrs"].get("class", "").replace(self.css_class, "el-select")
            widget["attrs"]["class"] = classes.strip()
        else:
            widget["attrs"]["data-no-combo"] = ""
        return context
