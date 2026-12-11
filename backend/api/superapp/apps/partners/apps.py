from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class PartnersConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'superapp.apps.partners'
    label = 'partners'
    verbose_name = _("Partners")

    def ready(self):
        from .signals import reviews  # noqa: F401  (connects the owner's email about a new review)
