from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from superapp.apps.backups.models.backup import Backup, backup_type_choices
from superapp.apps.backups.storage import PrivateBackupStorage
from superapp.apps.backups.tenancy import MULTI_TENANT_ENABLED, TenantAwareBaseModel, add_tenant_field


class RestoreTypeChoices:
    """
    A callable class to provide backup type choices from Django settings.
    This allows choices to be re-evaluated at runtime when needed.
    """

    def __iter__(self):
        backup_types = getattr(settings, "BACKUPS", {}).get("BACKUP_TYPES", {})
        for key, backup_type in backup_types.items():
            yield key, backup_type["name"]


class Restore(TenantAwareBaseModel):
    name = models.CharField(_("Name"), max_length=100, null=True, blank=True)  # noqa: DJ001
    file = models.FileField(
        _("File"),
        storage=PrivateBackupStorage,
        upload_to="restores/",
        blank=True,
        null=True,
    )
    backup = models.ForeignKey(
        Backup,
        on_delete=models.SET_NULL,
        related_name="restores",
        blank=True,
        null=True,
        verbose_name=_("Backup"),
        help_text=_("Optional. If selected, backup file path will override the file field."),
    )
    type = models.CharField(_("Restore Type"), max_length=50, choices=backup_type_choices, default="all_models")
    cleanup_existing_data = models.BooleanField(_("Cleanup existing data"), default=False)
    done = models.BooleanField(_("Done"), default=False)
    error = models.TextField(_("Error"), blank=True, default="")

    started_at = models.DateTimeField(_("Started at"), blank=True, null=True)
    finished_at = models.DateTimeField(_("Finished at"), blank=True, null=True)

    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    if MULTI_TENANT_ENABLED:

        class TenantMeta:
            tenant_field_name = "tenant_id"

    class Meta:
        verbose_name = _("Restore")
        verbose_name_plural = _("Restores")
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if self.backup:
            if not self.file:
                self.file = self.backup.file
        if not self.file:
            raise ValueError("File or backup must be provided.")
        super().save(*args, **kwargs)

    def __str__(self):
        if MULTI_TENANT_ENABLED and hasattr(self, "tenant"):
            return f"{self.name} ({self.tenant} - {self.created_at.strftime('%Y-%m-%d %H:%M:%S') if self.created_at else ''})"
        else:
            return f"{self.name} - {self.created_at.strftime('%Y-%m-%d %H:%M:%S') if self.created_at else ''}"


# The tenant field exists only when the project uses the multi_tenant app with a TENANT_MODEL
add_tenant_field(Restore, related_name="restores")
