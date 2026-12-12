import json

from django import forms
from django.conf import settings
from django.contrib.admin.widgets import AutocompleteSelect
from django.forms import Textarea, TextInput
from unfold.widgets import INPUT_CLASSES, TEXTAREA_CLASSES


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
