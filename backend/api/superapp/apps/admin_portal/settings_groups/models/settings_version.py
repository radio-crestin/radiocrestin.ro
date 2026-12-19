from django.db import models
from django.utils.translation import gettext_lazy as _


class SettingsVersion(models.Model):
    """How often each settings group was saved: a process keeps a group it read while its number stays the same."""

    label = models.CharField(_("settings group"), max_length=100, primary_key=True)
    version = models.PositiveBigIntegerField(_("version"), default=0)

    class Meta:
        verbose_name = _("settings version")
        verbose_name_plural = _("settings versions")
        default_permissions = ()

    def __str__(self) -> str:
        return f"{self.label} v{self.version}"
