import json

from django import forms
from django.conf import settings
from django.contrib.admin.widgets import AutocompleteSelect
from django.forms import Textarea, TextInput
from unfold.widgets import INPUT_CLASSES, TEXTAREA_CLASSES


class ChainedAdminSelect(AutocompleteSelect):
    def build_attrs(self, base_attrs, extra_attrs=None):
        """
        Set select2's AJAX attributes.

        Attributes can be set using the html5 data attribute.
        Nested attributes require a double dash as per
        https://select2.org/configuration/data-attributes#nested-subkey-options
        """
        attrs = super().build_attrs(base_attrs, extra_attrs=extra_attrs)
        attrs.setdefault("class", "")
        attrs.update(
            {
                "data-ajax--cache": "true",
                "data-ajax--delay": 250,
                "data-ajax--type": "GET",
                "data-ajax--url": self.get_url(),
                "data-app-label": self.field.model._meta.app_label,
                "data-model-name": self.field.model._meta.model_name,
                "data-field-name": self.field.name,
                "data-theme": "admin-autocomplete",
                "data-allow-clear": json.dumps(not self.is_required),
                "data-placeholder": "",  # Allows clearing of the input.
                "data-dynamic-filters": json.dumps(self.field.dynamic_filters),
                "data-automatically-select-unique-choice": json.dumps(self.field.automatically_select_unique_choice),
                "data-filters": json.dumps(self.field.filters),
                "lang": self.i18n_name,
                "class": (attrs["class"] + (" " if attrs["class"] else "") + "admin-autocomplete").replace(
                    "admin-autocomplete", "admin-autocomplete-chained"
                ),
            }
        )
        return attrs

    @property
    def media(self):
        extra = "" if settings.DEBUG else ".min"
        i18n_file = (f"admin/js/vendor/select2/i18n/{self.i18n_name}.js",) if self.i18n_name else ()
        return forms.Media(
            js=(
                f"admin/js/vendor/jquery/jquery{extra}.js",
                f"admin/js/vendor/select2/select2.full{extra}.js",
            )
            + i18n_file
            + (
                "admin/js/jquery.init.js",
                "admin_portal/js/autocomplete.chained.js",
            ),
            css={
                "screen": (
                    f"admin/css/vendor/select2/select2{extra}.css",
                    "admin/css/autocomplete.css",
                ),
            },
        )


class MarkdownEditorWidget(Textarea):
    """
    Markdown editor (EasyMDE) for instruction/prompt TextFields: edits raw
    markdown by default, with a toolbar carrying preview and side-by-side
    toggles. Assets are vendored under ``admin_portal/vendor/`` — no CDN.
    """

    class Media:
        js = (
            "admin_portal/vendor/easymde/easymde.min.js",
            "admin_portal/js/markdown_editor.js",
        )
        css = {
            "all": (
                "admin_portal/vendor/font-awesome/css/font-awesome.min.css",
                "admin_portal/vendor/easymde/easymde.min.css",
                "admin_portal/css/markdown_editor.css",
            )
        }

    def __init__(self, attrs=None):
        attrs = attrs or {}
        attrs.setdefault("rows", 12)
        attrs["data-markdown-editor"] = "true"
        super().__init__(
            attrs={
                **attrs,
                "class": " ".join([*TEXTAREA_CLASSES, attrs.get("class", "")]),
            }
        )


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
