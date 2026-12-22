from django.db import models
from django.utils.translation import gettext_lazy as _


class StreamCheckKind(models.TextChoices):
    OWN = 'own', _("The station's stream")
    HLS = 'hls', _("Radio Creștin (HLS)")


class StationStreamCheck(models.Model):
    """The latest check of one of the two ways a station is heard: its own server's stream, and our HLS copy of it
    (stations with a live-streaming pod). One row per station and kind, written every 5 minutes by
    radio_crestin_scraping services/stream_checks.py; the station's page shows them (admin/station_streams.py).

    Apart from StationsUptime, the station's one overall state (the apps' "offline", the outages): that is its pod's
    report when it has a pod, so it can't say which of the two stopped."""

    station = models.ForeignKey('Stations', verbose_name=_("Station"), on_delete=models.CASCADE,
                                related_name='stream_checks', db_index=False)
    kind = models.CharField(_("Stream"), max_length=8, choices=StreamCheckKind.choices)
    is_up = models.BooleanField(_("Is Up"))
    status_since = models.DateTimeField(_("Since"))
    checked_at = models.DateTimeField(_("Checked"))
    problem = models.CharField(_("Problem"), max_length=200, blank=True, default='')

    class Meta:
        verbose_name = _("stream check")
        verbose_name_plural = _("stream checks")
        db_table = 'station_stream_checks'
        constraints = [models.UniqueConstraint(fields=['station', 'kind'], name='station_stream_check_one')]

    def __str__(self):
        return f'{self.station_id} {self.kind}: {"up" if self.is_up else "down"}'
