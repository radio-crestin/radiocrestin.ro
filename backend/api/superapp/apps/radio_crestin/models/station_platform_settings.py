from django.db import models
from django.utils.translation import gettext_lazy as _


class StationPlatformSettings(models.Model):
    """One row: which platforms show a station only once it has allowed them in its agreement."""

    permission_required_platforms = models.JSONField(
        _("Need the station's permission"), default=list, blank=True,
        help_text=_("On these platforms a station shows only after it accepted its agreement and allowed the "
                    "platform. Elsewhere it shows until it answers."),
    )
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)

    class Meta:
        managed = True
        db_table = 'station_platform_settings'
        verbose_name = _("Station platform settings")
        verbose_name_plural = _("Station platform settings")

    def __str__(self):
        return str(_("Station Platform Settings"))

    @classmethod
    def load(cls) -> 'StationPlatformSettings':
        """The single settings row, created on first use."""
        return cls.objects.order_by('pk').first() or cls.objects.create()
