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
        import superapp.apps.radio_crestin.signals.stories  # noqa: F401
        import superapp.apps.radio_crestin.signals.website_rebuild  # noqa: F401
        import superapp.apps.radio_crestin.signals.station_playlist_items  # noqa: F401
        import superapp.apps.radio_crestin.signals.picture_copies  # noqa: F401
        import superapp.apps.radio_crestin.signals.station_platforms  # noqa: F401
        import superapp.apps.radio_crestin.signals.station_owners  # noqa: F401
        import superapp.apps.radio_crestin.signals.overview_cache  # noqa: F401
        import superapp.apps.radio_crestin.signals.unread_emails  # noqa: F401
        from superapp.apps.radio_crestin import overview_widgets

        overview_widgets.register()  # the admin Overview's widgets (/portal/)
        from superapp.apps.radio_crestin import foreign_labels

        foreign_labels.apply()  # other apps' English labels and permission names, in the admin's language
        _romanian_for_runserver()


def _romanian_for_runserver():
    """`manage.py runserver` shows the admin in Romanian without `make compilemessages`: a missing or stale .mo is
    built at start (superapp/catalogues.py), and a changed .po restarts the server, which builds it again."""
    import sys

    if 'runserver' not in sys.argv:
        return
    from pathlib import Path

    from django.conf import settings
    from django.utils.autoreload import autoreload_started

    from superapp import catalogues

    try:
        catalogues.build_stale()
    except OSError:  # a read-only checkout: the admin stays in English until make compilemessages
        catalogues.logger.warning('The Romanian catalogues could not be built: run make compilemessages.')

    def watch_catalogues(sender, **kwargs):
        sender.watch_dir(Path(settings.BASE_DIR) / 'locale', '**/*.po')

    autoreload_started.connect(watch_catalogues, weak=False, dispatch_uid='romanian_catalogues')
