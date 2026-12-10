from django.db import models
from django.utils.translation import gettext_lazy as _


class ApiDocs(models.Model):
    """No table: only the permission that opens the API docs page (``api_docs.view_api_docs``)."""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = [("view_api_docs", _("Can view the API documentation"))]
        verbose_name = _("API documentation")
        verbose_name_plural = _("API documentation")

    def __str__(self):
        return str(self._meta.verbose_name)
