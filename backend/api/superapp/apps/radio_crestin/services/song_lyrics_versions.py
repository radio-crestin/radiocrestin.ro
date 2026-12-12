"""A song's lyrics from each source (`SongLyricsVersion`), and which of them the song shows.

Best first: lyrics typed in the admin (they stay on the song as typed, `lyrics_source` manual), ours
(transcribed from the recording by the lyrics worker), then YouTube's. A version the worker found is
not what the recording sings (`matches_audio` False) is never shown. The song keeps a copy of the
one it shows, which the apps read (services/song_lyrics.py).

LRCLIB's versions are kept but never shown (the user, 2026-12-12: "don't use them also as just
lyrics as they are not matching all the time"): its timed lines follow a recording we can't tell is
the one a station plays (RVE Constanța's "All Is Well" sang 20 s off them), and its words were
another recording's often enough. Lyrics come from our own worker, which times the recording.
"""
from typing import Optional

from ..models import LyricsSource, SongLyricsVersion, Songs

# Resurse Creștine's verses first: people-written, found by the words sung and timed on the recording.
# Never LRCLIB's (see above).
PRIORITY = (LyricsSource.RESURSE_CRESTINE, LyricsSource.AI, LyricsSource.YOUTUBE)
SHOWN_FIELDS = ['lyrics', 'synced_lyrics', 'lyrics_source', 'synced_lyrics_on_recording', 'lyrics_sections',
                'updated_at']


def upsert(song: Songs, source: str, *, lyrics: str = '', synced_lyrics: str = '', **fields) -> SongLyricsVersion:
    """Stores what `source` has for the song and shows the best version on it."""
    version, _ = SongLyricsVersion.objects.update_or_create(
        song=song, source=source,
        defaults={'lyrics': (lyrics or '').strip(), 'synced_lyrics': (synced_lyrics or '').strip(), **fields},
    )
    choose(song)
    return version


def delete(song: Songs, source: str) -> None:
    SongLyricsVersion.objects.filter(song=song, source=source).delete()
    choose(song)


def best(song: Songs) -> Optional[SongLyricsVersion]:
    """The version the song should show, None without any worth showing."""
    usable = {version.source: version for version in song.lyrics_versions.all()
              if version.has_lyrics and version.matches_audio is not False}
    return next((usable[source] for source in PRIORITY if source in usable), None)


def editors_lyrics(song: Songs) -> bool:
    """Lyrics typed in the admin, or there from before sources were recorded: never replaced."""
    return song.lyrics_source == LyricsSource.MANUAL or (song.has_lyrics and not song.lyrics_source)


def choose(song: Songs) -> bool:
    """Shows the best version on the song unless editors' lyrics are there; True when it changed."""
    if editors_lyrics(song):
        return False
    version = best(song)
    shown = ((version.lyrics, version.synced_lyrics, version.source, version.synced_to_recording, version.sections)
             if version else ('', '', '', False, []))
    if shown == (song.lyrics, song.synced_lyrics, song.lyrics_source, song.synced_lyrics_on_recording,
                 song.lyrics_sections):
        return False
    (song.lyrics, song.synced_lyrics, song.lyrics_source, song.synced_lyrics_on_recording,
     song.lyrics_sections) = shown
    song.save(update_fields=SHOWN_FIELDS)
    return True
