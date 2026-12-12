"""The abstract model projects build on: it checks a ChainedForeignKey's chain even when a form leaves the field
out."""

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import models
from django.utils.text import capfirst
from django.utils.translation import gettext as _

from ..db_fields import ChainedForeignKey


class SuperAppBaseModel(models.Model):
    class Meta:
        abstract = True

    def clean_fields(self, exclude=None):
        """Each ChainedForeignKey checks its own chain when it is validated (``ChainedForeignKey.validate``). One a form
        leaves out is checked here: a dialog that edits only the field its chain depends on must not leave it pointing
        at a row the chain no longer allows. That error is the form's own, as the field isn't on it."""
        super().clean_fields(exclude=exclude)
        left_out = [
            field
            for field in self._meta.fields
            if isinstance(field, ChainedForeignKey) and field.name in (exclude or ())
            and not field.allows(self, getattr(self, field.attname))
        ]  # fmt: skip
        if left_out:
            raise ValidationError({NON_FIELD_ERRORS: [_not_chained(field) for field in left_out]})


def _not_chained(field: ChainedForeignKey) -> ValidationError:
    message = _("%(field)s isn't one of its available choices any more. Choose it again.")
    return ValidationError(message, code="invalid_choice", params={"field": capfirst(field.verbose_name)})
