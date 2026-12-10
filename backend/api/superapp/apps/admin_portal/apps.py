from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class AppConfig(AppConfig):
    name = "superapp.apps.admin_portal"
    verbose_name = _("Administration")
    default = True

    def ready(self):
        from . import checks  # noqa: F401  (registers the system checks)
        from .audit import signals as audit_signals
        from .ui import checks as ui_checks  # noqa: F401  (the admin theme's)

        audit_signals.connect()

        from . import unfold_patches
        unfold_patches.apply()
