from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _


class HlsListenerMinute(models.Model):
    """Radio Creștin's own listeners (HLS sessions live that minute) at one minute: a row for each station that had
    any, and the minute's total (`station` empty), written also when nobody listens, so a minute without it was not
    recorded (a gap, not 0). Written each minute by tasks/record_hls_listeners.py in one insert, kept as long as the
    now-playing history, rolled up into StationListeningDay (services/hls_listeners.py, services/listening_days.py)."""

    minute = models.DateTimeField(_("Minute"))
    station = models.ForeignKey('Stations', verbose_name=_("Station"), on_delete=models.CASCADE, null=True,
                                blank=True, related_name='hls_listener_minutes', db_index=False,
                                help_text=_("Empty: every station's listeners together."))
    listeners = models.PositiveIntegerField(_("Listeners"), default=0)

    class Meta:
        managed = True
        db_table = 'hls_listener_minutes'
        ordering = ('-minute',)
        verbose_name = _("HLS listener minute")
        verbose_name_plural = _("HLS listener minutes")
        constraints = [
            models.UniqueConstraint(fields=['minute', 'station'], name='hls_listener_minute_station'),
            models.UniqueConstraint(fields=['minute'], condition=Q(station__isnull=True),
                                    name='hls_listener_minute_total'),
        ]

    def __str__(self):
        return f"{self.minute:%Y-%m-%d %H:%M} · {self.station_id or '*'} · {self.listeners}"
