from django.db import models
from django.utils.translation import gettext_lazy as _

from ...storage.config import get_private_storage, get_public_storage


class RecordingStatus(models.TextChoices):
    PENDING = 'pending', _('Waiting for the lyrics worker')
    PROCESSING = 'processing', _('Being processed')
    DONE = 'done', _('Done')
    NO_MATCH = 'no_match', _('Not found on YouTube')
    NOT_A_SONG = 'not_a_song', _('Not a song')
    FAILED = 'failed', _('Failed')


class YoutubeKind(models.TextChoices):
    MUSIC_SONG = 'music_song', _('YouTube Music song')
    MUSIC_VIDEO = 'music_video', _('YouTube Music video')
    VIDEO = 'video', _('YouTube video')


class SongRecording(models.Model):
    """The recording of a song the lyrics worker found on YouTube, and where the worker is with it.

    The worker (`backend/lyrics_worker/`) finds the song on YouTube, has a small AI model confirm the
    match, stores its audio (private bucket) and cover (public bucket), gathers lyrics, times them
    on this recording, and computes its audio fingerprint: the streaming pods' live audio is matched
    against it to learn when the recording's 0:00 played (services/audio_sync.py).
    """
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)
    song = models.OneToOneField('Songs', verbose_name=_("Song"), on_delete=models.CASCADE, related_name='recording')

    status = models.CharField(_("Status"), max_length=16, choices=RecordingStatus.choices,
                              default=RecordingStatus.PENDING)
    # Plays in the week before it was queued: the worker takes the most played first.
    priority = models.IntegerField(_("Priority"), default=0)
    reprocess = models.BooleanField(
        _("Transcribe again"), default=False,
        help_text=_("The worker transcribes the lyrics from the recording itself, whatever YouTube and LRCLIB have."),
    )
    attempts = models.PositiveSmallIntegerField(_("Attempts"), default=0)
    refusals = models.PositiveSmallIntegerField(
        _("YouTube refusals in a row"), default=0,
        help_text=_("Times YouTube refused the worker for this song since it last finished it."),
    )
    leased_by = models.CharField(_("Worker"), max_length=64, blank=True, default='')
    leased_until = models.DateTimeField(_("Worker holds it until"), null=True, blank=True)
    processed_at = models.DateTimeField(_("Processed at"), null=True, blank=True)
    error = models.TextField(_("Last error"), blank=True, default='')

    youtube_video_id = models.CharField(_("YouTube video id"), max_length=16, blank=True, default='', db_index=True)
    youtube_kind = models.CharField(_("Found as"), max_length=16, choices=YoutubeKind.choices, blank=True, default='')
    youtube_title = models.TextField(_("Title on YouTube"), blank=True, default='')
    channel = models.ForeignKey('YoutubeChannel', verbose_name=_("YouTube channel"), on_delete=models.SET_NULL,
                                null=True, blank=True, related_name='recordings')
    duration_seconds = models.FloatField(_("Duration (s)"), null=True, blank=True)
    match_confidence = models.FloatField(
        _("Match confidence"), null=True, blank=True,
        help_text=_("How sure the AI check is that this video is the song (0-1)."),
    )
    match_reason = models.TextField(_("Why it matches"), blank=True, default='')

    audio = models.FileField(_("Audio"), storage=get_private_storage, upload_to='recordings/audio/',
                             max_length=255, blank=True)
    cover = models.FileField(_("Cover"), storage=get_public_storage, upload_to='recordings/covers/',
                             max_length=255, blank=True)
    # Chromaprint raw fingerprint: 32-bit little-endian items, one every `fingerprint_item_seconds`,
    # item 0 at `fingerprint_delay_seconds` into the recording.
    fingerprint = models.BinaryField(_("Audio fingerprint"), null=True, blank=True, editable=False)
    fingerprint_item_seconds = models.FloatField(_("Fingerprint step (seconds)"), null=True, blank=True,
                                                 editable=False)
    fingerprint_delay_seconds = models.FloatField(_("Fingerprint start (seconds)"), null=True, blank=True, editable=False)
    # Where the recording's sound starts (its leading silence): the song's start on a station that
    # plays it from its beginning.
    fingerprint_sound_start_seconds = models.FloatField(_("Sound starts at (seconds)"), null=True, blank=True,
                                                        editable=False)
    # When the fingerprint went into the index that finds songs by their sound
    # (services/fingerprint_index.py); empty: not yet, or a new fingerprint since.
    fingerprint_indexed_at = models.DateTimeField(_("Fingerprint indexed at"), null=True, blank=True, editable=False)
    lrclib_published_at = models.DateTimeField(
        _("Published to LRCLIB"), null=True, blank=True,
        help_text=_("When the worker sent the lyrics it transcribed to lrclib.net."),
    )
    # What the worker's small model says of the song, having heard 30 s of it (lyrics_worker/song_details.py):
    # its real title and artist, kind, language, genres, moods, themes, occasion, vocals, instruments,
    # tempo, Bible references, a one-line summary and the categories that fit.
    details = models.JSONField(_("What the song is like"), default=dict, blank=True, editable=False)
    # What the transcription heard of `youtube_video_id`, each word with its time, and by which model: a worker
    # that lands on the same upload reuses it instead of paying to hear it again.
    transcript = models.JSONField(_("Transcript"), default=dict, blank=True, editable=False)

    class Meta:
        verbose_name = _("Song recording")
        verbose_name_plural = _("Song recordings")
        db_table = 'song_recordings'
        indexes = [
            # The worker's queue: what is waiting, most played first.
            models.Index(fields=['-priority', '-id'], name='idx_song_rec_pending',
                         condition=models.Q(status='pending')),
            # Fingerprints waiting for the index (fingerprint_index.upsert).
            models.Index(fields=['id'], name='idx_song_rec_unindexed',
                         condition=models.Q(fingerprint__isnull=False, fingerprint_indexed_at__isnull=True)),
        ]

    def __str__(self):
        return f"{self.song} ({self.get_status_display()})"
