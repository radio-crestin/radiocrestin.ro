from django.core.exceptions import ValidationError
from django.db import models

from .audit.models import AuditEvent, AuditOutbox  # noqa: F401  (the audit trail's models belong to this app)
from .db_fields import ChainedForeignKey
from .ui.models import (  # noqa: F401  (the admin theme's models belong to this app)
    ColumnChoice,
    ExchangeUpload,
    UserPreference,
)


class SuperAppBaseModel(models.Model):
    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        for field in self._meta.fields:
            if isinstance(field, ChainedForeignKey):
                value = getattr(self, field.attname)
                if value is None:
                    # Nothing selected: whether that is allowed is checked by clean_fields (blank/null).
                    continue
                # Same filters the chained widget sends to the autocomplete view: the static filters,
                # plus each dynamic filter {remote lookup: local field name} with the local field's value.
                computed_filters = dict(field.filters)
                if isinstance(field.dynamic_filters, dict):
                    for lookup, local_field_name in field.dynamic_filters.items():
                        local_value = getattr(self, self._meta.get_field(local_field_name).attname)
                        if local_value is not None:
                            computed_filters[lookup] = local_value
                if not field.remote_field.model.objects.filter(
                    **{**computed_filters, field.target_field.attname: value}
                ).exists():
                    raise ValidationError(
                        {field.name: ValidationError(f"Invalid config for {field.name}", code="invalid")}
                    )
