from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from .package import APP


class AppConfig(AppConfig):
    """`label` stays "admin_portal" when the folder is renamed: its tables, migrations and permissions are named
    by it."""

    name = APP
    label = "admin_portal"
    verbose_name = _("Administration")
    default = True

    def ready(self):
        from . import checks  # noqa: F401  (registers the system checks)
        from .admin import safe_url_readonly
        from .audit import signals as audit_signals
        from .themes import checks as theme_checks  # noqa: F401  (SUPERAPP_THEME, SUPERAPP_THEME_ACCENT)
        from .themes import loaders as theme_loaders  # noqa: F401  (SUPERAPP_THEME changed in a test: its templates)
        from .ui import checks as ui_checks  # noqa: F401  (the admin theme's)

        audit_signals.connect()
        safe_url_readonly.install()

        from . import unfold_patches
        unfold_patches.apply()
