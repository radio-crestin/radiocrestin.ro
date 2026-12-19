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

    # Its parts' heights in px around the editor (markdown_editor.css, EasyMDE's): the toolbar, wide and on a phone
    # (two rows), the editor's padding and border, and the status bar.
    TOOLBAR_PX = (49, 79)
    FRAME_PX = 22
    STATUS_PX = 33

    @property
    def skeleton_px(self) -> tuple[int, int]:
        """Its height while a container's form loads (ui/containers.py field_height), wide and on a phone: the
        toolbar, the editor at its least height (markdown_editor.js: `rows` x 1.4em, at least 8em, of 14 px text)
        and the status bar. A longer text grows the editor after."""
        least = max(int(self.attrs.get("rows") or 12) * 1.4, 8) * 14 + self.FRAME_PX + self.STATUS_PX
        return round(self.TOOLBAR_PX[0] + least), round(self.TOOLBAR_PX[1] + least)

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
