from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class RadioCrestinConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'superapp.apps.radio_crestin'
    verbose_name = _("Radio Crestin")

    def ready(self):
        import superapp.apps.radio_crestin.signals.station_config_version  # noqa: F401
        import superapp.apps.radio_crestin.signals.auto_create_id3_fetcher  # noqa: F401
        import superapp.apps.radio_crestin.signals.announcements  # noqa: F401
        import superapp.apps.radio_crestin.signals.website_rebuild  # noqa: F401
        import superapp.apps.radio_crestin.signals.station_platforms  # noqa: F401
        import superapp.apps.radio_crestin.signals.overview_cache  # noqa: F401
        from superapp.apps.radio_crestin import overview_widgets

        overview_widgets.register()  # the admin Overview's widgets (/portal/)
        from superapp.apps.radio_crestin import foreign_labels

        foreign_labels.apply()  # other apps' English labels and permission names, in the admin's language
