from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from superapp.apps.backups.storage import PrivateBackupStorage
from superapp.apps.backups.tenancy import MULTI_TENANT_ENABLED, TenantAwareBaseModel, add_tenant_field


class BackupTypeChoices:
    """
    A callable class to provide backup type choices from Django settings.
    This allows choices to be re-evaluated at runtime when needed.
    """

    def __iter__(self):
        backup_types = getattr(settings, "BACKUPS", {}).get("BACKUP_TYPES", {})
        for key, backup_type in backup_types.items():
            yield key, backup_type["name"]


def backup_type_choices():
    """
    The backup types of settings.BACKUPS. A callable, so migrations refer to it instead of copying one project's
    types: the app's migrations stay the same in every project.
    """
    return list(BackupTypeChoices())


class Backup(TenantAwareBaseModel):
    name = models.CharField(_("Name"), max_length=100, null=True, blank=True)  # noqa: DJ001
    type = models.CharField(_("Backup Type"), max_length=50, choices=backup_type_choices, default="all_models")
    file = models.FileField(
        _("File"),
        storage=PrivateBackupStorage,
        upload_to="backups/",
        blank=True,
        null=True,
    )
    done = models.BooleanField(_("Done"), default=False)

    started_at = models.DateTimeField(_("Started at"), blank=True, null=True)
    finished_at = models.DateTimeField(_("Finished at"), blank=True, null=True)

    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    if MULTI_TENANT_ENABLED:

        class TenantMeta:
            tenant_field_name = "tenant_id"

    class Meta:
        verbose_name = _("Backup")
        verbose_name_plural = _("Backups")
        ordering = ["-created_at"]

    def __str__(self):
        if MULTI_TENANT_ENABLED and hasattr(self, "tenant"):
            return f"{self.name} ({self.type} of {self.tenant} from {self.created_at.strftime('%Y-%m-%d %H:%M:%S')})"
        else:
            return f"{self.name} ({self.type} from {self.created_at.strftime('%Y-%m-%d %H:%M:%S')})"


# The tenant field exists only when the project uses the multi_tenant app with a TENANT_MODEL
add_tenant_field(Backup, related_name="backups")
