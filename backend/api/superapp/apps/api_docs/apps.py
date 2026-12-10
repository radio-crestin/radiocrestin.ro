from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ApiDocsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "superapp.apps.api_docs"
    label = "api_docs"
    verbose_name = _("API documentation")

    def ready(self):
        from . import checks  # noqa: F401  (registers the system checks)
