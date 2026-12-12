from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _
from .artists import Artists
from .content_categories import ContentCategory
from .on_demand import on_demand_field
from ...storage.config import get_private_storage, get_public_storage


class LyricsSource(models.TextChoices):
    """Where lyrics come from, best first: a song shows the best it has (services/song_lyrics_versions.py)."""
    MANUAL = 'manual', _('Typed in the admin')
    RESURSE_CRESTINE = 'resurse_crestine', _('Resurse Creștine (resursecrestine.ro, via church-hub)')
    AI = 'ai', _('Transcribed by our lyrics worker')
    YOUTUBE = 'youtube', _('YouTube')
    LRCLIB = 'lrclib', _('LRCLIB (lrclib.net)')


class NotASong(models.TextChoices):
    """What a row of the songs table is when it is not a song (services/song_names.py not_a_song)."""
    PROGRAMME = 'programme', _('Programme or daily devotional')
    TALK = 'talk', _('Sermon, talk, news, ad or spot')
    BIBLE_READING = 'bible_reading', _('Bible reading')
    MARKED = 'marked', _('Marked not a song in the admin')


LYRICS_FIELDS = ('lyrics', 'synced_lyrics')


class Songs(models.Model):
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)
    name = models.TextField(_("Name"))
    artist = models.ForeignKey(Artists, verbose_name=_("Artist"), on_delete=models.CASCADE, null=True, blank=True)
    thumbnail = models.ImageField(
        _("Thumbnail"),
        storage=get_public_storage,
        upload_to='songs/',
        blank=True,
        null=True,
    )
    thumbnail_url = models.URLField(_("Thumbnail URL"), blank=True, null=True)
    dirty_metadata = models.BooleanField(_("Dirty Metadata"), default=False, help_text=_("Created from automatic metadata scraping (eligible for cleanup)"))
    lyrics = models.TextField(
        _("Lyrics"), blank=True, default='',
        help_text=_("The words of the song, one line per line, a blank line between verses."),
    )
    synced_lyrics = models.TextField(
        _("Synced lyrics"), blank=True, default='',
        help_text=_('LRC: each line starts with when it is sung, as in "[01:23.45] Doamne, Tu ești"; '
                    'the apps light up each line as it is sung.'),
    )
    lyrics_source = models.CharField(
        _("Lyrics source"), max_length=16, choices=LyricsSource.choices, blank=True, default='',
    )
    lyrics_sections = models.JSONField(
        _("Lyrics' parts"), default=list, db_default=[], blank=True, editable=False,
        help_text=_("The shown lyrics' parts (verse, chorus, bridge...), by line number: SongLyricsVersion.sections."),
    )
    resurse_crestine_url = models.URLField(
        _("Resurse Creștine page"), max_length=500, blank=True, default='', db_default='',
        help_text=_("The song at Resurse Creștine (resursecrestine.ro), found by the lyrics worker from the words "
                    "sung, in church-hub's library: its verses are the lyrics shown, and this page is their source."),
    )
    lyrics_checked_at = models.DateTimeField(
        _("Lyrics looked up at"), null=True, blank=True,
        help_text=_("When LRCLIB was last asked for this song's lyrics."),
    )
    not_a_song = models.CharField(
        _("Not a song"), max_length=20, choices=NotASong.choices, blank=True, default='', db_default='', db_index=True,
        help_text=_("What it is, when it is not a song; empty for a song. Set when a station first sends it, and "
                    "by the cleanup: it stays in the table, flagged, and is never processed nor looked up."),
    )
    lyrics_not_needed = models.BooleanField(
        _("No lyrics to show"), default=False,
        help_text=_("A jingle, promo, news, sermon, Bible reading or instrumental: it has no lyrics to show. "
                    "Kept off the list of songs without lyrics and never looked up on LRCLIB."),
    )
    synced_lyrics_on_recording = models.BooleanField(
        _("Synced lyrics timed on its recording"), default=False, db_default=False, editable=False,
        help_text=_("Their times count from 0:00 of the song's recording, which the stations' audio is matched to."),
    )
    # Kept with the song so the now-playing payloads can say so without loading the lyrics.
    # The song as its makers publish it: their audio file, and where it is listened to. Filled by editors (later
    # from the artists themselves); the apps' YouTube link prefers youtube_url to the recording the worker found.
    audio = models.FileField(_("Audio"), storage=get_private_storage, upload_to='songs/audio/', blank=True,
                             help_text=_("The song's audio file, as its makers give it."))
    duration_seconds = models.FloatField(_("Duration (s)"), null=True, blank=True)
    youtube_url = models.URLField(_("YouTube"), blank=True, default='', max_length=500)
    spotify_url = models.URLField(_("Spotify"), blank=True, default='', max_length=500)
    apple_music_url = models.URLField(_("Apple Music"), blank=True, default='', max_length=500)
    has_lyrics = models.BooleanField(_("Has lyrics"), default=False, editable=False)
    on_demand = on_demand_field()
    # Kept by services/on_demand.py from this song's, its artist's and its YouTube channel's decisions.
    on_demand_available = models.BooleanField(_("Available on demand"), default=False, db_default=False, editable=False)
    categories = models.ManyToManyField(
        ContentCategory, verbose_name=_("Categories"), related_name='songs', blank=True, db_table='song_categories',
        help_text=_("Its mood or theme. While it plays, the TV apps show pictures of the same categories more often."),
    )

    class Meta:
        managed = True
        verbose_name = _("song")
        verbose_name_plural = _("songs")
        db_table = 'songs'
        constraints = [
            models.UniqueConstraint(
                fields=['name', 'artist'],
                name='unique_song_artist',
                condition=models.Q(artist__isnull=False)
            ),
            models.UniqueConstraint(
                fields=['name'],
                name='unique_song_no_artist',
                condition=models.Q(artist__isnull=True)
            )
        ]
        indexes = [
            models.Index(fields=['id'], name='idx_songs_on_demand', condition=models.Q(on_demand_available=True)),
            # A copied thumbnail replaces its URL on every song showing it (tasks/copy_thumbnail.py).
            models.Index(fields=['thumbnail_url'], name='songs_thumbnail_url_idx'),
        ]
        ordering = ('artist', 'name')

    def __str__(self):
        artist_name = self.artist.name if self.artist else "Unknown Artist"
        return f"{self.name} - {artist_name}"

    def clean(self):
        from ..services.song_lyrics import parse_lrc
        if self.synced_lyrics.strip() and not parse_lrc(self.synced_lyrics):
            raise ValidationError({'synced_lyrics': _(
                'No line has a time. Start each line with one, as in "[01:23.45] Doamne, Tu ești".')})

    def save(self, *args, **kwargs):
        if self.thumbnail:
            self.thumbnail_url = self.thumbnail.url
        self.has_lyrics = bool(self.lyrics.strip() or self.synced_lyrics.strip())
        update_fields = kwargs.get('update_fields')
        if update_fields is not None and set(update_fields) & set(LYRICS_FIELDS):
            kwargs['update_fields'] = {*update_fields, 'has_lyrics'}
        super(Songs, self).save(*args, **kwargs)
