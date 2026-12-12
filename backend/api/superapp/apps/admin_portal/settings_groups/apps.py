from typing import Any

from django.apps import AppConfig
from django.db.models.signals import post_migrate
from django.utils.translation import gettext_lazy as _

from ..package import here


def every_group(sender: Any = None, using: str = "default", apps: Any = None, **kwargs: Any) -> None:
    """After migrate: every settings group gets its row (with its fields' defaults) and its version row (0).

    So a new group needs no data migration, and ``load()`` answers the same before and after the first save. A row
    that is there is never touched. The rows are written through the migrated state's models (``apps``): after
    ``migrate <app> <older>`` or ``zero``, a group whose table that state doesn't have is passed over.
    """
    from django.apps import apps as registry  # noqa: PLC0415

    from .models import ROW  # noqa: PLC0415
    from .registry import settings_groups  # noqa: PLC0415

    state = apps or registry
    try:
        versions = state.get_model(SettingsGroupsConfig.label, "SettingsVersion")
    except LookupError:  # this app itself was migrated back
        versions = None
    for group in settings_groups():
        try:
            model = state.get_model(group._meta.label)
        except LookupError:  # its table is not there in this state
            continue
        if versions is not None:
            versions.objects.using(using).get_or_create(label=group._meta.label)
        model._default_manager.using(using).bulk_create([model(pk=ROW)], ignore_conflicts=True)


class SettingsGroupsConfig(AppConfig):
    name = here(".settings_groups")
    label = "superapp_settings"
    verbose_name = _("Settings")
    # Fixed here, so the component's migrations don't depend on the project's DEFAULT_AUTO_FIELD.
    default_auto_field = "django.db.models.AutoField"

    def ready(self) -> None:
        from django.core.signals import request_finished, request_started  # noqa: PLC0415

        from . import (
            checks,  # noqa: F401, PLC0415  (registers the system checks)
            versions,  # noqa: PLC0415
        )

        request_started.connect(versions.request_began, dispatch_uid="superapp-settings-request-start")
        request_finished.connect(versions.request_ended, dispatch_uid="superapp-settings-request-end")
        # Every app's post_migrate is sent after all migrations ran; this receiver needs only one of them.
        post_migrate.connect(every_group, sender=self, dispatch_uid="superapp-settings-every-group")
