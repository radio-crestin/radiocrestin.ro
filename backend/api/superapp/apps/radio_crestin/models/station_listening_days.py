from django.db import models
from django.utils.translation import gettext_lazy as _


class StationListeningDay(models.Model):
    """One station's audience and plays on one calendar day in Bucharest, rolled up from the now-playing history
    (services/listening_days.py), so the partner portal can show a month while the history keeps 7 days.

    A listener count stands from its report until the next one, at most LONGEST_REPORT (a longer silence is a gap,
    not an audience): `listener_seconds` adds listeners × seconds, `reported_seconds` the seconds a count stood, so
    the day's average is their ratio. Hours are the hours of the day in Bucharest (0-23).

    The `hls_` fields are Radio Creștin's own listeners (HLS), apart from the counts the station's servers report:
    `hls_recorded_seconds` the seconds of the day we recorded them (the same for every station; 0: not recorded, a
    gap), `hls_listener_seconds` listeners × seconds; `total_peak_listeners` the most at once of both together.
    """

    # No index of its own: the unique constraint below starts with it.
    station = models.ForeignKey('Stations', verbose_name=_("Station"), on_delete=models.CASCADE,
                                related_name='listening_days', db_index=False)
    day = models.DateField(_("Day"))
    listener_seconds = models.BigIntegerField(_("Listener seconds"), default=0)
    reported_seconds = models.PositiveIntegerField(_("Seconds with a listener count"), default=0)
    peak_listeners = models.PositiveIntegerField(_("Peak listeners"), null=True, blank=True)
    plays = models.PositiveIntegerField(_("Songs played"), default=0)
    songs = models.PositiveIntegerField(_("Different songs"), default=0)
    listener_seconds_by_hour = models.JSONField(_("Listener seconds by hour"), default=list)
    reported_seconds_by_hour = models.JSONField(_("Seconds with a listener count by hour"), default=list)
    hls_listener_seconds = models.BigIntegerField(_("HLS listener seconds"), default=0)
    hls_recorded_seconds = models.PositiveIntegerField(_("Seconds with HLS listeners recorded"), default=0)
    hls_peak_listeners = models.PositiveIntegerField(_("HLS peak listeners"), null=True, blank=True)
    total_peak_listeners = models.PositiveIntegerField(_("Peak listeners, servers and HLS"), null=True, blank=True)
    hls_listener_seconds_by_hour = models.JSONField(_("HLS listener seconds by hour"), default=list)
    hls_recorded_seconds_by_hour = models.JSONField(_("Seconds with HLS listeners recorded by hour"), default=list)

    class Meta:
        managed = True
        db_table = 'station_listening_days'
        ordering = ('station', 'day')
        verbose_name = _("station listening day")
        verbose_name_plural = _("station listening days")
        constraints = [
            models.UniqueConstraint(fields=['station', 'day'], name='station_listening_day_unique'),
        ]
        indexes = [models.Index(fields=['day'], name='station_listening_day_day')]

    def __str__(self):
        return f"{self.station_id} · {self.day:%Y-%m-%d}"
