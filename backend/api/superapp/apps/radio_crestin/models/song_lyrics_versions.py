from django.db import models
from django.utils.translation import gettext_lazy as _

from .songs import LyricsSource


class SongLyricsVersion(models.Model):
    """A song's lyrics as one source has them. The song shows the best one
    (services/song_lyrics_versions.py): typed in the admin, then ours (transcribed by the lyrics
    worker), then YouTube's, then LRCLIB's; never one whose words are not what the recording sings."""
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)
    song = models.ForeignKey('Songs', verbose_name=_("Song"), on_delete=models.CASCADE, related_name='lyrics_versions')
    source = models.CharField(_("Source"), max_length=16, choices=LyricsSource.choices)
    lyrics = models.TextField(_("Lyrics"), blank=True, default='')
    synced_lyrics = models.TextField(_("Synced lyrics"), blank=True, default='')
    synced_to_recording = models.BooleanField(
        _("Timed on the recording"), default=False,
        help_text=_("Its times count from 0:00 of the song's recording, which the stations' audio is matched to."),
    )
    matches_audio = models.BooleanField(
        _("Matches what is sung"), null=True, blank=True,
        help_text=_("Empty until the worker compared these words with the recording."),
    )
    audio_similarity = models.FloatField(_("Similarity to what is sung"), null=True, blank=True)
    language = models.CharField(_("Language"), max_length=8, blank=True, default='')
    external_id = models.CharField(_("Id at the source"), max_length=64, blank=True, default='')
    sections = models.JSONField(
        _("Parts"), default=list, blank=True,
        help_text=_('The song\'s parts, [{"kind": "verse"|"pre_chorus"|"chorus"|"bridge"|"intro"|"outro"|"spoken", '
                    '"first": 1, "last": 4}], by line number of the timed lines (else of the lyrics\' lines).'),
    )
    word_times = models.JSONField(
        _("Each word's time"), default=list, blank=True, editable=False,
        help_text=_('Each timed line\'s words with the seconds each was heard, [[["Har,", 1.0, 1.3], ...], ...]; '
                    'null times for a word not heard.'),
    )

    class Meta:
        verbose_name = _("Song lyrics version")
        verbose_name_plural = _("Song lyrics versions")
        db_table = 'song_lyrics_versions'
        constraints = [models.UniqueConstraint(fields=['song', 'source'], name='unique_song_lyrics_source')]

    def __str__(self):
        return f"{self.song_id} ({self.source})"

    @property
    def has_lyrics(self):
        return bool(self.lyrics.strip() or self.synced_lyrics.strip())
