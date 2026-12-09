from django.db import models
from django.utils.translation import gettext_lazy as _


class StationsNowPlayingHistory(models.Model):
    timestamp = models.DateTimeField(_("Timestamp"))
    # `timestamp` orders a station's rows and says when a row can still
    # appear; this is the song start the API shows for the row. They differ
    # for listener-count rows, which repeat the start of their song.
    song_started_at = models.DateTimeField(
        _("Song started at"),
        blank=True,
        null=True,
        help_text=_("When the song of this row started playing. Listener-count changes repeat the start of the song they belong to. Empty on rows written before this field existed, where the timestamp is the song start."),
    )
    recording_started_at = models.DateTimeField(
        _("Recording started at"), null=True, blank=True,
        help_text=_("When 0:00 of the song's recording played on the station, measured by matching the "
                    "stream's audio to it (services/audio_sync.py). Empty until measured."),
    )
    recording_rate = models.FloatField(
        _("Recording rate"), null=True, blank=True,
        help_text=_("Seconds of the recording the station plays each second (1.008: 0.8% faster than our "
                    "copy), measured from two windows of its audio. Empty until measured: then 1."),
    )
    recording_measured_at = models.DateTimeField(
        _("Recording first matched at"), null=True, blank=True,
        help_text=_("Start of the first window of the station's audio found in the recording: a later one "
                    "measures the rate from it."),
    )
    audio_started_at = models.DateTimeField(
        _("Audio started at"), null=True, blank=True,
        help_text=_("When the song started to be heard on the station, found by matching the stream's audio "
                    "to its recording; Song started at is when its title changed. Empty until measured."),
    )
    icy_delay_seconds = models.FloatField(
        _("ICY title delay"), null=True, blank=True,
        help_text=_("Seconds from when the song started to be heard to when the station's ICY title for it "
                    "was read (positive: the title came late); the station's delay offset is set from these."),
    )
    recording_match_ber = models.FloatField(
        _("Recording match error"), null=True, blank=True,
        help_text=_("Share of fingerprint bits that differed at the match: lower is surer (unrelated audio ~0.5)."),
    )
    station = models.ForeignKey(
        'Stations',
        verbose_name=_("Station"),
        on_delete=models.CASCADE,
        related_name='now_playing_history',
    )
    song = models.ForeignKey(
        'Songs',
        verbose_name=_("Song"),
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='played_history',
    )
    listeners = models.IntegerField(_("Listeners"), blank=True, null=True)

    # Multiple timestamp sources for song change detection
    id3_timestamp = models.DateTimeField(
        _("ID3 Metadata Timestamp"),
        blank=True,
        null=True,
        help_text=_("When ID3 stream metadata indicated a song change"),
    )
    scraper_timestamp = models.DateTimeField(
        _("Scraper Timestamp"),
        blank=True,
        null=True,
        help_text=_("When external metadata scraper detected a song change"),
    )
    timestamp_source = models.CharField(
        _("Timestamp Source"),
        max_length=20,
        blank=True,
        default='',
        help_text=_("Which source triggered this history entry (id3_metadata, scraper)"),
    )

    class Meta:
        managed = True
        verbose_name = _("Station Now Playing History")
        verbose_name_plural = _("Station Now Playing History")
        db_table = 'stations_now_playing_history'
        ordering = ('-timestamp',)
        indexes = [
            models.Index(fields=['station', '-timestamp'], name='idx_snph_station_ts'),
            models.Index(fields=['timestamp', 'station'], name='idx_snph_ts_station'),
        ]

    def __str__(self):
        return f"NowPlaying #{self.pk} ({self.timestamp})"

    @property
    def song_start(self):
        """The start of this row's song, as the API reports it."""
        return self.song_started_at or self.timestamp
