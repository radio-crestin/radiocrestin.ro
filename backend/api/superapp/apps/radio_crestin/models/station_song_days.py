from django.db import models
from django.utils.translation import gettext_lazy as _


class StationSongDay(models.Model):
    """One song on one station on one Bucharest day: its plays (song starts that day) and the audience while it
    played, as StationListeningDay counts it. Kept SONG_DAYS_KEPT days (services/listening_days.py)."""

    station = models.ForeignKey('Stations', verbose_name=_("Station"), on_delete=models.CASCADE,
                                related_name='song_days', db_index=False)
    song = models.ForeignKey('Songs', verbose_name=_("Song"), on_delete=models.CASCADE, related_name='station_days',
                             db_index=False)
    day = models.DateField(_("Day"))
    plays = models.PositiveIntegerField(_("Plays"), default=0)
    listener_seconds = models.BigIntegerField(_("Listener seconds"), default=0)
    reported_seconds = models.PositiveIntegerField(_("Seconds with a listener count"), default=0)

    class Meta:
        managed = True
        db_table = 'station_song_days'
        ordering = ('station', 'day', 'song')
        verbose_name = _("station song day")
        verbose_name_plural = _("station song days")
        constraints = [
            # Also the index for one owner's stations over a range of days.
            models.UniqueConstraint(fields=['station', 'day', 'song'], name='station_song_day_unique'),
        ]
        indexes = [models.Index(fields=['day'], name='station_song_day_day')]

    def __str__(self):
        return f"{self.station_id} · {self.song_id} · {self.day:%Y-%m-%d}"
