from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class RadioCrestinScrapingConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'superapp.apps.radio_crestin_scraping'
    verbose_name = _("Metadata scraping")
