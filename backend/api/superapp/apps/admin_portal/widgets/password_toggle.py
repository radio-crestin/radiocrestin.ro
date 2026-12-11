import json

from django import forms
from django.conf import settings
from django.contrib.admin.widgets import AutocompleteSelect
from django.forms import Textarea, TextInput
from unfold.widgets import INPUT_CLASSES, TEXTAREA_CLASSES


class PasswordToggleWidget(TextInput):
    """
    Deprecated: use ``SecretInput`` (or list the field in ``secret_fields`` on
    ``SuperAppModelAdmin``). Kept unchanged so projects that use or subclass it
    keep working; it will be removed in a later major version.

    A password field with buttons to show/hide and copy the value.
    """

    template_name = "admin/password_toggle_widget.html"

    class Media:
        js = ("admin_portal/js/password_toggle.js",)

    def __init__(self, attrs=None, render_value=False):
        super().__init__(attrs)
        self.render_value = render_value

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"]["type"] = "password"
        return context
