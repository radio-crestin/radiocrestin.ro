from django.db import models
from django.utils.translation import gettext_lazy as _


class SongTermKind(models.TextChoices):
    GENRE = 'genre', _('Genre (MusicBrainz)')
    MOOD = 'mood', _('Mood (AllMusic)')
    THEME = 'theme', _("Theme (a hymnal's topical index)")
    INSTRUMENT = 'instrument', _('Instrument (MusicBrainz)')
    OCCASION = 'occasion', _('Occasion (the Christian year, life events)')


class SongTerm(models.Model):
    """A word the lyrics worker's AI describes songs with (SongRecording.details), named by a standard rather
    than picked from a list, with how many songs it describes (services/song_terms.py counts them each
    hour). A term enough songs share is established: the vocabulary grows from what the AI keeps saying,
    and a word it said once stays out of filters."""
    ESTABLISHED_AT = 5

    kind = models.CharField(_("Kind"), max_length=20, choices=SongTermKind.choices)
    name = models.CharField(_("Name"), max_length=60)
    songs = models.PositiveIntegerField(_("Songs"), default=0, help_text=_("Songs the AI described with it."))
    updated_at = models.DateTimeField(_("Counted at"), auto_now=True)

    class Meta:
        db_table = 'song_terms'
        verbose_name = _("Song term")
        verbose_name_plural = _("Song terms")
        ordering = ['kind', '-songs', 'name']
        constraints = [models.UniqueConstraint(fields=['kind', 'name'], name='unique_song_term')]

    def __str__(self):
        return f'{self.get_kind_display()}: {self.name}'

    @property
    def established(self) -> bool:
        return self.songs >= self.ESTABLISHED_AT
