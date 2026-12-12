"""A read-only URLField value is a link only when Django would link it.

Unfold (0.112) links any read-only URLField value (unfold/fields.py), so a stored javascript: URL, which an import can
save because it skips the form's validation, becomes a clickable link for view-only users and for readonly_fields.
Django's own read-only display (admin.utils.display_for_field) links a value only after URLValidator accepts it, and
shows any other value as text. install(), run from the app's ready(), makes every read-only field Unfold's Fieldline
builds this class: the record page and its inline rows, a container's locked strip, the summary rail and the editor.
Drop it once Unfold applies Django's check.

It also shows a field its admin edits in the rich-text editor (admin/rich_text.py) as its words, a block per line,
never as markup.
"""

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import models
from django.utils.html import conditional_escape
from unfold import forms as unfold_forms
from unfold.fields import UnfoldAdminReadonlyField

from ..widgets.rich_text import rich_text_html, shows_rich_text


def is_linkable_url(value: str) -> bool:
    try:
        URLValidator()(value)
    except ValidationError:
        return False
    return True


class SafeUrlReadonlyField(UnfoldAdminReadonlyField):
    def _get_contents(self):
        if self.resolved_field:
            field, _attr, value = self.resolved_field
            if isinstance(field, models.URLField) and value and not is_linkable_url(value):
                return conditional_escape(value)
            if value and shows_rich_text(self.model_admin, field):
                return rich_text_html(str(value))
        return super()._get_contents()


def install() -> None:
    unfold_forms.UnfoldAdminReadonlyField = SafeUrlReadonlyField
