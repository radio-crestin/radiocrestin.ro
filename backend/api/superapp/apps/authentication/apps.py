from django.apps import AppConfig
from django.db.models.signals import post_migrate

_synced_for: list[int] = []


def sync_roles_after_migrate(sender, apps=None, using="default", plan=None, **kwargs):
    """After every migrate: the role groups exactly as SUPERAPP_ROLES declares (roles.py). post_migrate comes once per
    app; the first call makes every app's content types and permissions, so a role can name any app's permission
    whichever app migrated last, then syncs once."""
    run = id(plan)
    if run in _synced_for or apps is None:
        return
    try:
        apps.get_model("authentication", "RoleGroup")
        apps.get_model("authentication", "User")._meta.get_field("role")
    except LookupError:
        return  # migrated back to before the roles: nothing to sync
    except Exception:  # noqa: BLE001 - FieldDoesNotExist, the same reason
        return
    _synced_for.append(run)
    from django.apps import apps as global_apps
    from django.contrib.auth.management import create_permissions
    from django.contrib.contenttypes.management import create_contenttypes

    from . import roles

    for config in global_apps.get_app_configs():
        create_contenttypes(config, verbosity=0, using=using)
        create_permissions(config, verbosity=0, using=using)
    roles.sync(apps)


class ApiConfig(AppConfig):
    name = "superapp.apps.authentication"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from . import (
            checks,  # noqa: F401 - registers the system checks
            passkey_stored,
            signals,  # noqa: F401 - connects the receivers
            totp_once,
        )

        totp_once.install()
        passkey_stored.install()
        self.add_profile_sections()
        post_migrate.connect(sync_roles_after_migrate, dispatch_uid="superapp_authentication_sync_roles")

    @staticmethod
    def add_profile_sections():
        """The account's sections on admin-portal's Personal details, when the portal has that page."""
        from .urls import has_profile

        if has_profile():
            from . import profile_sections

            profile_sections.register()
