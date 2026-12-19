from django.utils.translation import gettext_lazy as _

from .songs import Songs


class SongWithoutLyrics(Songs):
    """The songs without lyrics, as the admin lists them for editors: most played lately first
    (`admin/song_without_lyrics.py`)."""

    class Meta:
        proxy = True
        verbose_name = _("Song without lyrics")
        verbose_name_plural = _("Songs without lyrics")
