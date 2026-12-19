import json
from typing import Any

from django import forms
from django.conf import settings
from django.contrib.admin.widgets import AutocompleteSelect
from django.forms import Textarea, TextInput
from django.utils.html import format_html, strip_tags
from unfold.widgets import INPUT_CLASSES, TEXTAREA_CLASSES

SECRET_MASK = "••••••••"


def masked(value: Any) -> str:
    """A secret as every read-only display shows it: whether one is set ("••••••••", else "-"), never its value.
    `value` is the value or its rendered display (unfold's readonly_preprocess_fields hand over the display)."""
    is_set = strip_tags(str(value if value is not None else "")).strip() not in ("", "-")
    return format_html('<span class="el-muted">{}</span>', SECRET_MASK if is_set else "-")


class SecretInput(TextInput):
    """
    Single-line secret input (API keys, tokens): the value is masked by default
    and the field carries buttons to reveal and copy it.

    Applied automatically by ``SuperAppModelAdmin`` to fields listed in an
    admin's ``secret_fields``; can also be set as a widget explicitly.
    """

    template_name = "admin/secret_input.html"
    input_type = "password"

    class Media:
        js = ("admin_portal/js/secret_widget.js",)
        css = {"all": ("admin_portal/css/secret_widget.css",)}

    def __init__(self, attrs=None):
        attrs = attrs or {}
        super().__init__(
            attrs={
                "autocomplete": "new-password",
                **attrs,
                "class": " ".join([*INPUT_CLASSES, attrs.get("class", "")]),
            }
        )


class SecretTextarea(Textarea):
    """
    Multi-line secret (service account JSON, PEM keys): blurred while a value
    is present, with reveal and copy buttons. Same component contract as
    ``SecretInput``.
    """

    template_name = "admin/secret_textarea.html"

    class Media:
        js = ("admin_portal/js/secret_widget.js",)
        css = {"all": ("admin_portal/css/secret_widget.css",)}

    def __init__(self, attrs=None):
        attrs = attrs or {}
        attrs.setdefault("rows", 6)
        super().__init__(
            attrs={
                **attrs,
                "class": " ".join([*TEXTAREA_CLASSES, attrs.get("class", "")]),
            }
        )

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        # Only mask when there is something to hide — a blurred empty textarea
        # would make pasting a new secret needlessly awkward.
        masked = bool(value) and str(value) not in ("null", "{}", "[]")
        if masked:
            context["widget"]["attrs"]["class"] += " secret-masked"
        context["widget"]["masked"] = masked
        return context
