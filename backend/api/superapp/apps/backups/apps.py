from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class BackupsConfig(AppConfig):
    name = "superapp.apps.backups"
    verbose_name = _("Backups and restores")  # translated: the admin shows it (permissions, breadcrumbs)

    def ready(self):
        import superapp.apps.backups.signals  # noqa: F401

        # Enable/disable the backup PeriodicTask rows after migrate and when beat starts. Not here: ready() also
        # runs inside the ASGI server's event loop, where database queries raise SynchronousOnlyOperation.
        from .schedule import connect_periodic_task_sync

        connect_periodic_task_sync(self)
