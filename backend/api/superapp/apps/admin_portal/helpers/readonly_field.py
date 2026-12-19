"""Read-only fields that render a custom_html_field (decorators/) as HTML: installed into Django's admin helpers
when this module is imported."""

from django.contrib.admin import helpers
from django.contrib.admin.utils import lookup_field
from django.core.exceptions import ObjectDoesNotExist

from ..admin.safe_url_readonly import SafeUrlReadonlyField


class SuperAppAdminReadonlyField(SafeUrlReadonlyField):
    def is_custom_html_field(self) -> bool:
        field, obj, model_admin = (
            self.field["field"],
            self.form.instance,
            self.model_admin,
        )

        try:
            f, attr, config = lookup_field(field, obj, model_admin)
        except (AttributeError, ValueError, ObjectDoesNotExist):
            return False

        return hasattr(attr, "custom_html_field") and attr.custom_html_field


helpers.AdminReadonlyField = SuperAppAdminReadonlyField
