"""The words the lyrics worker's AI describes songs with (`SongTerm`), counted over every song.

The worker names genres, moods, themes, instruments and occasions as standards name them, not from lists sent
with each question (backend/lyrics_worker/lyrics_worker/song_details.py). `upsert` counts, from every recording's
`details`, how many songs each term describes: a term becomes established once SongTerm.ESTABLISHED_AT songs
share it. Counted afresh each time (tasks/count_song_terms.py), so merges, deletions and songs described
again never leave a count wrong; a term no song has any more stays, at 0.
"""
from collections import Counter

from ..models import SongRecording, SongTerm, SongTermKind

FIELDS = {SongTermKind.GENRE: 'genres', SongTermKind.MOOD: 'moods', SongTermKind.THEME: 'themes',
          SongTermKind.INSTRUMENT: 'instruments', SongTermKind.OCCASION: 'occasion'}
MAX_NAME = 60


def _terms(details: dict):
    for kind, field in FIELDS.items():
        values = details.get(field)
        for value in {values} if isinstance(values, str) else set(values) if isinstance(values, list) else ():
            if isinstance(value, str) and value.strip():
                yield kind, value.strip()[:MAX_NAME]


def upsert() -> int:
    """Each term's songs counted again; returns how many terms there are."""
    counted = Counter()
    recordings = SongRecording.objects.exclude(details={}).values_list('details', flat=True)
    for details in recordings.iterator(chunk_size=2000):
        if isinstance(details, dict):
            counted.update(set(_terms(details)))
    SongTerm.objects.bulk_create(
        [SongTerm(kind=kind, name=name, songs=songs) for (kind, name), songs in counted.items()],
        update_conflicts=True, unique_fields=['kind', 'name'], update_fields=['songs', 'updated_at'], batch_size=1000)
    gone = [term.pk for term in SongTerm.objects.filter(songs__gt=0).only('kind', 'name')
            if (term.kind, term.name) not in counted]
    SongTerm.objects.filter(pk__in=gone).update(songs=0)
    return len(counted)
