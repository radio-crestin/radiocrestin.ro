from django.db import models
from django.utils.translation import gettext_lazy as _


class StationsUptime(models.Model):
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)
    timestamp = models.DateTimeField(_("Timestamp"))
    station = models.OneToOneField('Stations', verbose_name=_("Station"), on_delete=models.CASCADE, related_name='uptime')
    is_up = models.BooleanField(_("Is Up"))
    # The row is overwritten by every report, so this is the only trace of when the state last changed.
    status_since = models.DateTimeField(
        _("Since"), null=True, blank=True,
        help_text=_("When the station last went up or down: the first report of its current state. Rows from before "
                    "11 Dec 2026 start at their report then (\"since at least\")."),
    )
    latency_ms = models.IntegerField(_("Latency (ms)"), default=-1)
    raw_data = models.JSONField(_("Raw Data"))

    class Meta:
        managed = True
        verbose_name = _("uptime")
        verbose_name_plural = _("uptime")
        db_table = 'stations_uptime'
        ordering = ('-timestamp',)

    def __str__(self):
        return f"{self.station} is {'up' if self.is_up else 'down'} - {self.latency_ms}ms  ({self.timestamp})"
