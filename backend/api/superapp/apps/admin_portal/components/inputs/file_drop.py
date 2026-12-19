"""A file drop zone: a dashed area to drop files on or click to choose them, then the chosen files with their
sizes (and the upload's progress while an htmx form sends them). It is Django's ClearableFileInput underneath: the
current file as a link, "Clear" for a field that may be empty, the same name and value.

    contract = forms.FileField(required=False, widget=FileDropInput())
    photos = forms.FileField(widget=FileDropInput(attrs={"multiple": True, "accept": "image/*"}),
                             help_text=_("PNG or JPG, at most 5 MB each."))

The native file input covers the zone, so dropping and choosing work without JavaScript; the script only lists the
files and lights the zone while something is dragged over it.
"""

from __future__ import annotations

from typing import Any

from django import forms
from django.utils.translation import gettext_lazy as _

from .base import ThemedWidget


class FileDropInput(ThemedWidget, forms.ClearableFileInput):
    css_class = "el-drop-input"
    template_name = "components/inputs/file_drop.html"
    prompt = _("Drop a file here, or choose one")
    prompt_many = _("Drop files here, or choose them")

    def __init__(self, attrs: dict[str, Any] | None = None) -> None:
        # attrs={"multiple": True} takes several files (value_from_datadict gives a list: the field must take one).
        self.allow_multiple_selected = bool((attrs or {}).get("multiple"))
        super().__init__(attrs)

    def extra_context(self, name: str, value: Any, attrs: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG002
        many = bool(attrs.get("multiple"))
        return {"prompt": self.prompt_many if many else self.prompt, "many": many}
