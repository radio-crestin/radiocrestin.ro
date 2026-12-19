"""A search field: the magnifier, a clear button while it holds text, and a key that focuses it from anywhere on the
page ("/" by default, shown as a hint until the field has the focus or a value). With "/" the field is the page's
search: the theme's own "/" (js/components/list.js) focuses it, as it does a list's search.

    q = forms.CharField(required=False, widget=SearchInput())
    q = forms.CharField(required=False, widget=SearchInput(shortcut="", attrs={"placeholder": _("Search orders")}))
"""

from __future__ import annotations

from typing import Any

from django import forms
from django.utils.translation import gettext as _

from .base import ThemedWidget


class SearchInput(ThemedWidget, forms.TextInput):
    input_type = "search"
    css_class = "el-control-input"
    template_name = "components/inputs/search.html"

    def __init__(self, attrs: dict[str, Any] | None = None, *, shortcut: str = "/") -> None:
        self.shortcut = shortcut
        super().__init__(attrs)

    def extra_context(self, name: str, value: Any, attrs: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG002
        # The clear button shows while the field is not showing its placeholder: there must be one.
        attrs.setdefault("placeholder", _("Search"))
        attrs.setdefault("autocomplete", "off")
        if self.shortcut == "/":
            # The page's "/" (js/components/list.js) focuses the field marked as the page's search.
            attrs.setdefault("data-list-search", "")
        return {"shortcut": self.shortcut}
