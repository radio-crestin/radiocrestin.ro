from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _


class StationOutage(models.Model):
    """A time a station's stream was down, as its uptime reports said (services/uptime.py reads them): opened by the
    report that found it down, closed by the one that found it up again (radio_crestin_scraping's uptime service,
    only when the state flips). `ended_at` is empty while it is still down. Kept a year; recorded from the day this
    table was made (nothing before it can be known: StationsUptime keeps only the latest report)."""

    station = models.ForeignKey('Stations', verbose_name=_("Station"), on_delete=models.CASCADE,
                                related_name='outages', db_index=False)
    started_at = models.DateTimeField(_("Down since"))
    ended_at = models.DateTimeField(_("Up again at"), null=True, blank=True)
    reason = models.CharField(_("Reason"), max_length=200, blank=True, default='')

    class Meta:
        verbose_name = _("outage")
        verbose_name_plural = _("outages")
        db_table = 'station_outages'
        indexes = [
            models.Index(fields=['station', 'started_at'], name='station_outage_station'),
            models.Index(fields=['started_at'], name='station_outage_started'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['station'], condition=Q(ended_at__isnull=True),
                                    name='station_outage_one_open'),
        ]

    def __str__(self):
        return f'{self.station_id}: {self.started_at:%Y-%m-%d %H:%M}'
