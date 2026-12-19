"""Rich text, field by field: the admin names the TextFields that edit in the rich-text editor."""

from typing import Any

from django.core import checks
from django.core.exceptions import FieldDoesNotExist

from ..widgets import RichTextWidget


class RichTextFieldsMixin:
    """Edits the TextFields named in ``rich_text_fields`` in the rich-text editor (widgets/rich_text.py); every other
    TextField stays unfold's plain textarea. SuperAppModelAdmin and the inlines (admin/inlines.py) have it::

        class ArticleAdmin(SuperAppModelAdmin):
            rich_text_fields = ("body",)

        class NewsletterAdmin(SuperAppModelAdmin):  # every TextField of the admin
            formfield_overrides = {**SuperAppModelAdmin.formfield_overrides, models.TextField: {"widget": RichTextWidget}}

    A named field stores the HTML Trix writes. The editor wins over ``formfield_overrides``; a widget given to the field
    itself (a form's ``Meta.widgets``, a secret field's) wins over the editor. A name that isn't a field of the
    admin's model, or a ``rich_text_fields`` that isn't a list or tuple, is an error of Django's admin checks
    (admin_portal.E005), naming the admin and the name."""

    rich_text_fields: tuple[str, ...] = ()

    def formfield_for_dbfield(self, db_field: Any, request: Any, **kwargs: Any) -> Any:
        if db_field.name in self.rich_text_fields and "widget" not in kwargs:
            kwargs["widget"] = RichTextWidget
        return super().formfield_for_dbfield(db_field, request, **kwargs)  # type: ignore[misc]

    def check(self, **kwargs: Any) -> list[checks.CheckMessage]:
        return [*super().check(**kwargs), *self.rich_text_field_errors()]  # type: ignore[misc]

    def rich_text_field_errors(self) -> list[checks.CheckMessage]:
        admin = type(self).__qualname__
        if not isinstance(self.rich_text_fields, list | tuple):
            return [self.rich_text_error(f"{admin}.rich_text_fields must be a list or tuple of field names.")]
        return [
            self.rich_text_error(f"{admin}.rich_text_fields names {name!r}, not a field of {self.model._meta.label}.")
            for name in self.rich_text_fields
            if not self.model_has_field(name)
        ]

    def model_has_field(self, name: str) -> bool:
        try:
            self.model._meta.get_field(name)  # type: ignore[attr-defined]
        except FieldDoesNotExist:
            return False
        return True

    def rich_text_error(self, message: str) -> checks.Error:
        return checks.Error(message, obj=type(self), id="admin_portal.E005")
