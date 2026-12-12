from typing import Any

from django.core.exceptions import ValidationError
from django.db import router
from django.db.models import ForeignKey, Model, QuerySet
from django.utils.translation import gettext_lazy as _


class ChainedForeignKey(ForeignKey):
    """
    A ForeignKey field that supports chained filtering of related objects.

    The filters are enforced, not only shown: a saved value must be one of the chained choices (``validate``, run by
    ``full_clean`` and so by every ModelForm with this field, the admin's included), whatever the model's base class.
    A form that leaves the field out (a dialog editing only the field the chain depends on) skips that check; on a
    ``SuperAppBaseModel`` the chain is checked then too. A django-import-export resource checks it with
    ``Meta.clean_model_instances = True``.

    The filters and dynamic_filters parameters accept any valid Django filter expressions
    that can be passed to QuerySet.filter(). This includes:
    - Exact matches: {'field': value}
    - Lookups: {'field__gt': value, 'field__contains': value}
    - Q objects for complex queries
    - Related field lookups: {'related_field__field': value}

    Example usage:

    class MyModel(models.Model):
        foreingkey_field_1 = models.ForeignKey(
            'MyForeingModel',
            on_delete=models.PROTECT,
            blank=True,
            null=True,
        )
        field_2 = ChainedForeignKey(
            'MyOptionsModel',
            on_delete=models.PROTECT,
            blank=True,
            null=True,
            related_name='default_organization_profiles',
            filters={
                "is_visible": True,
            },
            dynamic_filters={
                "option_foreingkey_field_1": "foreingkey_field_1",
            }
        )

    class MyOptionsModel(models.Model):
        is_visible = models.BooleanField(default=True)
        option_foreingkey_field_1 = models.ForeignKey(
            'MyForeingModel',
            on_delete=models.PROTECT,
            blank=True,
            null=True,
        )

    In this example:
    - field_2 will only show MyOptionsModel instances where is_visible=True
    - field_2 will be dynamically filtered based on the value of foreingkey_field_1
    - The dynamic filter will be applied as {"option_foreingkey_field_1": "<<value of foreingkey_field_1>>"}
    """

    default_error_messages = {
        "not_chained": _("Select a valid choice. That choice is not one of the available choices."),
    }

    def __init__(self, *args, **kwargs):
        """
        Initialize the ChainedForeignKey field.

        Args:
            filters (dict): Static filters to apply to the queryset. Can use any valid Django
                filter expression including lookups, Q objects, and related field queries.
            dynamic_filters (dict|bool): Dynamic filters to apply based on other field values.
                If True, uses default dynamic filtering behavior.
                If False, disables dynamic filtering.
                If dict, maps local field names to related model field names. Supports
                the same filter expressions as the filters parameter.
            automatically_select_unique_choice (bool): If True and only one choice is available,
                automatically select it.
        """
        self.filters = kwargs.pop("filters", {})
        self.dynamic_filters = kwargs.pop("dynamic_filters", {})
        self.automatically_select_unique_choice = kwargs.pop("automatically_select_unique_choice", False)
        super().__init__(*args, **kwargs)

    def chained_choices(self, model_instance: Model) -> QuerySet:
        """The rows this field may point to on ``model_instance``, as the chained select lists them
        (autocomplete/views.py): the static filters, plus each dynamic filter with the value of the local field it
        names (left out while that field is empty)."""
        lookups = dict(self.filters or {})
        if isinstance(self.dynamic_filters, dict):
            for lookup, local_name in self.dynamic_filters.items():
                local_value = getattr(model_instance, model_instance._meta.get_field(local_name).attname)
                if local_value is not None:
                    lookups[lookup] = local_value
        remote_model = self.remote_field.model
        using = router.db_for_read(remote_model, instance=model_instance)
        return remote_model._base_manager.using(using).filter(**lookups)

    def allows(self, model_instance: Model, value: Any) -> bool:
        """Whether ``value`` (the remote key) is one of the chained choices on ``model_instance``; none always is."""
        if value is None:
            return True
        return self.chained_choices(model_instance).filter(**{self.remote_field.field_name: value}).exists()

    def validate(self, value: Any, model_instance: Model) -> None:
        super().validate(value, model_instance)
        if not self.allows(model_instance, value):
            raise ValidationError(self.error_messages["not_chained"], code="invalid_choice")
