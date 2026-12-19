from django.db import models
from django.utils.translation import gettext_lazy as _


class SongVariantSource(models.TextChoices):
    SCRAPER = 'scraper', _('A station scraper')
    POD = 'pod', _("A station's streaming pod")
    WORKER = 'worker', _("The lyrics worker's AI, after hearing it")
    EDITOR = 'editor', _('An editor')
    EXISTING = 'existing', _('A song that was already there')


class SongVariant(models.Model):
    """One way a song is written (services/song_variants.py): every title and artist whose `key` is the same
    are this song, so a station's new spelling finds it instead of making a duplicate.

    Kept with what the station sent and which station sent it first, to find what a parser gets wrong.
    """
    key = models.CharField(
        _("Key"), max_length=500, unique=True,
        help_text=_("The title and artist without case, diacritics, punctuation, \"feat.\" and words such as "
                    "\"Official Video\"; the artist's words in alphabetical order."),
    )
    song = models.ForeignKey('Songs', verbose_name=_("Song"), on_delete=models.CASCADE, related_name='variants')
    name = models.TextField(_("Title"), blank=True, default='')
    artist_name = models.TextField(_("Artist"), blank=True, default='')
    raw_title = models.TextField(
        _("Raw title"), blank=True, default='',
        help_text=_("The whole title the station sent (its stream title), when it sends one."),
    )
    raw_name = models.TextField(_("Title as sent"), blank=True, default='')
    raw_artist = models.TextField(_("Artist as sent"), blank=True, default='')
    station = models.ForeignKey('Stations', verbose_name=_("First sent by"), on_delete=models.SET_NULL,
                                null=True, blank=True, related_name='+')
    source = models.CharField(_("Found by"), max_length=16, choices=SongVariantSource.choices,
                              default=SongVariantSource.SCRAPER)
    created_at = models.DateTimeField(_("First seen"), auto_now_add=True)
    merged_song_id = models.PositiveIntegerField(
        _("Merged from song"), null=True, blank=True, editable=False, db_index=True,
        help_text=_("The id of the duplicate song this spelling was, before it was merged into this one."),
    )

    class Meta:
        verbose_name = _("Song variant")
        verbose_name_plural = _("Song variants")
        db_table = 'song_variants'
        ordering = ('created_at',)

    def __str__(self):
        return f"{self.artist_name} - {self.name}" if self.artist_name else self.name
