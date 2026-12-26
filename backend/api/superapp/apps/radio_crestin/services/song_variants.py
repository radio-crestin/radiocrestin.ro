"""One row per song: every way stations write it is a variant of it (SongVariant), found by its key.

- `find_or_create`: what every source of now playing calls (the Celery scrapers, the streaming pods).
  A spelling seen before is one indexed lookup. A new one is put right by song_names.tidy, and its key
  (case, diacritics, punctuation, "feat." and words such as "Official Video" dropped; the artist's words
  in alphabetical order, without group words: "Grupul Saron" is "Saron") finds the song any other spelling
  made; else one of the artist's songs it is one with (a typo, a title cut short or with words added:
  song_names.one_song). Only a song never seen is made, flagged when it is not a song (a programme,
  sermon, Bible reading, ad: song_names.not_a_song) so nothing processes it.
- `merge`: a duplicate's plays, reviews, lyrics, recording, categories and spellings go to the song
  kept; the duplicate is deleted.
- `rename`: the song's real title and artist (the lyrics worker's, after hearing it); a song already
  called that is merged.
- `upsert`: the songs made before variants, a batch at a time (tasks/dedupe_songs.py): each is put right
  by the rules and merged into the song its key names, so duplicates go away over time. Then the artists:
  those with one key ("Alin si Emima Timofte", "Alin & Emima Timofte") become one, named as the rules
  write it ("Sunny Tranca, Cristina Chirigut" for "Sunny Tranca ,Cristina Chirigut"), and an artist no
  song names any more, that no editor touched, is deleted. Once that backlog is done, each run merges one
  batch of artists' near-duplicate titles (`merge_near_duplicates`), and once a day the artists written two
  ways that have a song of the same title (`merge_artist_spellings`) and the letters stations' servers lost
  (`restore_lost_letters`).

The lyrics worker finds the rest before spending on them: a song whose YouTube upload another song
already has is merged into it (song_recordings.py).
"""
import difflib
import functools
import hashlib
import logging
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Optional

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone

from ..models import (
    Artists, RecordingStatus, Reviews, SongLyricsVersion, SongRecording, Songs, SongVariant, SongVariantSource,
    StationsNowPlaying, StationsNowPlayingHistory,
)
from ..models.songs import NotASong
from . import on_demand, song_lyrics_versions, song_names

logger = logging.getLogger(__name__)

MAX_KEY = 500
CONNECTORS = frozenset({'si', 'and', 'cu', 'x'})
# One artist's songs the near-duplicate pass reads at a time (merge_near_duplicates), and how far apart in
# alphabetical order two of its titles may be to be compared.
NEAR_ARTISTS, NEAR_WINDOW = 300, 25
NEAR_CURSOR = 'near-duplicates-after-artist'
# Two spellings of one artist (merge_artist_spellings): this alike, with a song of the same title, once a day.
ALIKE_ARTISTS, ARTIST_SPELLINGS_DONE, ARTIST_SPELLINGS_SECONDS = 0.92, 'artist-spellings-merged', 24 * 3600
# A lead artist's song credited with others after it (merge_lead_artists), once a day.
LEAD_ARTISTS_DONE = 'lead-artists-merged'
# Songs with a letter a station's server lost (restore_lost_letters), once a day. In a title a "?" before a letter, or
# after a piece of its bytes; in an artist's name, any.
LOST_LETTERS_DONE = 'lost-letters-restored'
LOST_IN_TITLE = '\\?[a-zA-ZăâîșțĂÂÎȘȚ?]|[ČÈÃĂÄ]\\?|[ČĂ][™›š˘®]|\ufffd'
LOST_IN_ARTIST = LOST_IN_TITLE + '|\\?'
# What a "?" may be in a name we have, and what a letter sent without its marks may be (_lost_letters).
LOST_LETTER_CLASS = "[ăĂâÂîÎșȘțȚşŞţŢ'’]"
MARKED_LETTERS = {'a': '[aăâ]', 'A': '[AĂÂ]', 'i': '[iî]', 'I': '[IÎ]', 's': '[sșş]', 'S': '[SȘŞ]', 't': '[tțţ]',
                  'T': '[TȚŢ]'}
MAX_LOST_NAMES = 20
# A known artist: named by at least this many songs as their artist, and by a third as many as their title.
KNOWN_ARTIST_SONGS = 5
KNOWN_ARTIST_SECONDS = 24 * 3600
# Artists the catalogue knew before its rebuild: known from their first song, not their fifth.
SEEDED_ARTISTS = settings.BASE_DIR / 'assets' / 'known_artists.txt'
ARTIST_ALIASES = settings.BASE_DIR / 'assets' / 'artist_aliases.txt'
# Letters some stations cannot send (rve-hunedoara: "Cristian Vduva i Cristiana").
DROPPABLE_LETTERS = '[ăĂșȘțȚşŞţŢ]'
MAX_LETTERED_NAME = 120
LETTERED_TITLE_WORDS = 3
BATCH = 2000


@dataclass(frozen=True)
class Sent:
    """What a station sent, as received: for the variant it makes."""
    raw_title: str = ''
    name: str = ''
    artist: str = ''
    station_id: Optional[int] = None
    source: str = SongVariantSource.SCRAPER


_words = song_names.words


def artist_key(name: Optional[str]) -> str:
    """The key every spelling of one artist shares (_spelling_key); an alias an editor confirmed has its
    artist's (ARTIST_ALIASES: "Beni Buble" is "Beniamin Buble")."""
    key = _spelling_key(song_names.NAME_NUMBER.sub('', name or '') or name)     # "David Lela (2)" is David Lela
    kept = _aliases().get(key)
    return _spelling_key(kept) if kept else key


def _spelling_key(name: Optional[str]) -> str:
    """An artist's words in order, without "și", "&" or a group word ("Grupul Saron" is "Saron";
    song_names.GROUP_WORDS) unless nothing else is left."""
    named = [w for w in _words(name) if w not in CONNECTORS]
    return ' '.join(sorted([w for w in named if w not in song_names.GROUP_WORDS] or named))[:300]


@functools.cache
def _aliases() -> dict[str, str]:
    """Each alias's key, and the name kept for it."""
    lines = ARTIST_ALIASES.read_text(encoding='utf-8').splitlines()
    return {_spelling_key(alias): kept.strip() for line in lines if not line.startswith('#')
            for alias, separator, kept in [line.partition(' = ')] if separator}


@functools.cache
def _seeded_artists() -> frozenset[str]:
    lines = SEEDED_ARTISTS.read_text(encoding='utf-8').splitlines()
    return frozenset(key for line in lines if not line.startswith('#') and (key := artist_key(line)))


def key_of(title: Optional[str], artist: Optional[str]) -> str:
    """The key every spelling of one song shares; '' when there is no title."""
    title_words = song_names.title_words(title)
    if not title_words:
        return ''
    return f"{artist_key(artist)}|{' '.join(title_words)}"[:MAX_KEY]


def known_artist(name: str) -> bool:
    """Whether many songs name `name` as their artist and few as their title (song_names.tidy), or the catalogue
    did before its rebuild (SEEDED_ARTISTS)."""
    if (key := artist_key(name)) in _seeded_artists() and (' ' in key or len(name.split()) == 1):
        return True     # a name of one word alone: "Miriam &" is no "Miriam"
    # Hashed: a key holds spaces and any letter, which some caches refuse (CacheKeyWarning).
    cache_key = f'known-artist:{hashlib.sha1(key_of(name, "").encode()).hexdigest()}'
    known = cache.get(cache_key)
    if known is None:
        as_artist = Songs.objects.filter(artist__name=name).count()
        known = as_artist >= KNOWN_ARTIST_SONGS and Songs.objects.filter(name=name).count() * 3 < as_artist
        cache.set(cache_key, known, KNOWN_ARTIST_SECONDS)
    return known


def _variant_song(key: str) -> Optional[Songs]:
    if not key:
        return None
    variant = SongVariant.objects.filter(key=key).select_related('song__artist').first()
    return variant.song if variant else None


def _named(title: str, artist_name: Optional[str]) -> Optional[Songs]:
    songs = Songs.objects.filter(name=title).select_related('artist')
    return (songs.filter(artist__name=artist_name) if artist_name else songs.filter(artist__isnull=True)).first()


def _song_for(title: str, artist_name: Optional[str]) -> Optional[Songs]:
    """The song written so: by its variants, else (made before variants) by its name."""
    return _variant_song(key_of(title, artist_name)) or _named(title, artist_name)


def _artist_name(song: Songs) -> Optional[str]:
    return song.artist.name if song.artist else None


def remember(song: Songs, title: Optional[str], artist: Optional[str], sent: Sent = Sent()) -> None:
    """`song` is how this title and artist are written; a key another song holds stays with it."""
    key = key_of(title, artist)
    if not key:
        return
    try:
        with transaction.atomic():
            SongVariant.objects.get_or_create(key=key, defaults={
                'song': song, 'name': title or '', 'artist_name': artist or '', 'raw_title': sent.raw_title or '',
                'raw_name': sent.name or '', 'raw_artist': sent.artist or '', 'station_id': sent.station_id,
                'source': sent.source})
    except IntegrityError:
        pass    # another process wrote the key first


def _artist_rank(artist: Artists) -> tuple:
    """An editor's artist first, then one with a music-on-demand decision or a picture, then the one most
    songs name."""
    return (not artist.dirty_metadata, bool(artist.on_demand), bool(artist.thumbnail or artist.thumbnail_url),
            Songs.objects.filter(artist=artist).count(), -artist.id)


def _named_right(artist: Artists, sent: Optional[str] = None) -> Artists:
    """The artist with its name spaced as the rules write it, and written as `sent` writes it when that is
    better written (_better_written: "AURICA MURASAN", "Traian DORZ", "Ioan Taranu" as "Aurica Murasan",
    "Traian Dorz", "Ioan Țăranu"), when no other artist has that name. A name an editor wrote stays: one not
    scraped, nor as a station sent it."""
    name = _aliases().get(_spelling_key(artist.name)) or song_names.spaced(artist.name)
    name = name[:1].upper() + name[1:]     # "rromii din Bacesti" as "Rromii din Bacesti"
    if (sent and _spelling_key(sent) not in _aliases() and _better_written(sent, name) and artist_key(sent) == artist_key(name)
            and (artist.dirty_metadata or SongVariant.objects.filter(raw_artist=artist.name).exists())):
        name = sent
    if name and name != artist.name and not Artists.objects.filter(name=name).exists():
        artist.name = name
        artist.save(update_fields=['name', 'updated_at'])
    return artist


def _case_faults(name: str) -> int:
    """How far a name is from a name's capitals: its words in capitals ("Traian DORZ": 1), or all of its words
    when it is written in small letters. A word of two letters may be an acronym's ("TB Music")."""
    words = re.findall(r'[^\W\d_]+', name or '')
    if words and all(word.islower() for word in words):
        return len(words)
    return sum(1 for word in words if len(word) > 2 and word.isupper())


def _better_written(one: str, other: str) -> bool:
    """Whether `one` writes a name better than `other`: fewer words in capitals or small letters without losing
    diacritics, or more diacritics without more such words (user: diacritics win)."""
    faults, other_faults = _case_faults(one), _case_faults(other)
    diacritics, other_diacritics = _diacritics(one), _diacritics(other)
    return ((faults < other_faults and diacritics >= other_diacritics)
            or (faults <= other_faults and diacritics > other_diacritics))


def _diacritics(text: str) -> int:
    return sum(1 for c in unicodedata.normalize('NFKD', text or '') if unicodedata.combining(c))


def _written_marks(text: str) -> int:
    """A title's diacritics and the hyphens inside its words ("S-a născut"): how much of its writing a station
    kept. Keys drop both, so the spelling with more finds the song and names it (user: hyphens and diacritics win)."""
    return _diacritics(text) + len(re.findall(r'(?<=[^\W\d_])-(?=[^\W\d_])', text or ''))


def _artist(name: Optional[str], dirty_metadata: bool = True, spelled_right: bool = False) -> Optional[Artists]:
    """The artist named so, or written so (its key), or a new one. `spelled_right`: `name` is how the
    artist writes itself (the lyrics worker's), so a scraped artist written so takes it."""
    if not name:
        return None
    if exact := Artists.objects.filter(name=name).first():
        return exact
    if same := list(Artists.objects.filter(key=artist_key(name))):
        artist = max(same, key=_artist_rank)
        if spelled_right and artist.dirty_metadata:
            artist.name = name
            artist.save(update_fields=['name', 'updated_at'])
            return artist
        return _named_right(artist, name)
    if lettered := _with_letters_back(name):
        return lettered
    try:
        with transaction.atomic():
            artist, _ = Artists.objects.get_or_create(name=name, defaults={'dirty_metadata': dirty_metadata})
    except IntegrityError:
        artist = Artists.objects.get(name=name)
    return artist


def _with_letters_back(name: str) -> Optional[Artists]:
    """The one artist `name` is with some of ă, ș, ț left out ("Cristian Vduva i Cristiana" is "Cristian Văduva
    și Cristiana"); None when there is none, or more than one."""
    if re.search(DROPPABLE_LETTERS, name) or not 6 <= len(name) <= MAX_LETTERED_NAME:
        return None     # a station's text makes the pattern: a long one would make it costly
    found = list(Artists.objects.filter(name__regex=_letters_between(name)).exclude(name=name)[:2])
    return found[0] if len(found) == 1 else None


def _letters_between(text: str) -> str:
    """A Postgres pattern for `text` with any of ă, ș, ț before or after each of its characters."""
    return '^' + DROPPABLE_LETTERS + '?' + ''.join(re.escape(c) + DROPPABLE_LETTERS + '?' for c in text) + '$'


def _with_letters_from_songs(title: str) -> str:
    """`title` as the songs we have write it with the ă, ș or ț its station left out in words that are words without
    them too, so song_names could not tell ("O noapte sfânt" is "O noapte sfântă"): the spelling most songs have.
    Only a title of LETTERED_TITLE_WORDS words: "Colind" and "Colindă" are two songs."""
    if len(title.split()) < LETTERED_TITLE_WORDS or len(title) > MAX_LETTERED_NAME:
        return title
    spellings = (Songs.objects.filter(name__iregex=_letters_between(title)).values('name')
                 .annotate(songs=Count('pk')).order_by('-songs', 'name').values_list('name', flat=True)[:10])
    lettered = [name for name in spellings if _droppable(name) > _droppable(title)]
    return lettered[0] if lettered else title


def _droppable(text: str) -> int:
    return len(re.findall(DROPPABLE_LETTERS, text or ''))


def _drop_if_unused(artist: Optional[Artists]) -> None:
    """Deletes an artist no song names, that no editor touched."""
    if (artist is not None and artist.dirty_metadata and not artist.on_demand
            and not (artist.thumbnail or artist.thumbnail_url) and not Songs.objects.filter(artist=artist).exists()):
        artist.delete()


@transaction.atomic
def merge_artists(duplicate: Artists, into: Artists) -> Artists:
    """`duplicate`'s songs go to `into` (a song `into` already has is merged with it), and its picture
    and music-on-demand decision when `into` has none; `duplicate` is deleted."""
    if duplicate.pk == into.pk:
        return into
    for song in Songs.objects.filter(artist=duplicate):
        same = Songs.objects.filter(name=song.name, artist=into).first()
        if same is None:
            Songs.objects.filter(pk=song.pk).update(artist=into)
            continue
        kept, merged = keeper(song, same)
        merge(merged, kept)
        if kept.pk == song.pk:
            Songs.objects.filter(pk=song.pk).update(artist=into)
    changed = []
    if not into.on_demand and duplicate.on_demand:
        into.on_demand = duplicate.on_demand
        changed.append('on_demand')
    if not (into.thumbnail or into.thumbnail_url) and duplicate.thumbnail_url:
        into.thumbnail_url = duplicate.thumbnail_url
        changed.append('thumbnail_url')
    if changed:
        into.save(update_fields=[*changed, 'updated_at'])
    better_name = duplicate.name
    duplicate.delete()
    _named_right(into, better_name)      # "Ioan Taranu" merged with "Ioan Țăranu" keeps "Ioan Țăranu"
    if 'on_demand' in changed:
        on_demand.upsert(Songs.objects.filter(artist=into))
    return into


def upsert_artists(limit: int = BATCH) -> int:
    """Keys up to `limit` artists made before keys, and makes each key one artist, named as the rules
    write it; returns how many were keyed."""
    artists = list(Artists.objects.filter(key='').order_by('id')[:limit])
    for artist in artists:
        artist.key = artist_key(artist.name)
    Artists.objects.bulk_update(artists, ['key'], batch_size=500)
    keys = {artist.key for artist in artists if artist.key}
    shared = (Artists.objects.filter(key__in=keys).values('key').annotate(count=Count('id'))
              .filter(count__gt=1).values_list('key', flat=True))
    for key in shared:
        same = sorted(Artists.objects.filter(key=key), key=_artist_rank, reverse=True)
        for duplicate in same[1:]:
            merge_artists(duplicate, same[0])
    for artist in Artists.objects.filter(pk__in=[a.pk for a in artists]):
        _named_right(artist)
    return len(artists)


def _create(title: str, artist_name: Optional[str], defaults: dict) -> Songs:
    artist = _artist(artist_name, defaults.get('dirty_metadata', True))
    try:
        with transaction.atomic():
            song, _ = Songs.objects.get_or_create(name=title, artist=artist, defaults=defaults)
    except IntegrityError:
        song = Songs.objects.get(name=title, artist=artist)
    return song


def _with_thumbnail(song: Songs, thumbnail_url: Optional[str]) -> Songs:
    """A cover for a song without one; a song's cover is not swapped for each station's."""
    if thumbnail_url and not song.thumbnail_url:
        song.thumbnail_url = thumbnail_url
        song.save(update_fields=['thumbnail_url', 'updated_at'])
    return song


def _lost_letters(text: str) -> str:
    """A Postgres pattern for `text` whose "?" each stand for one letter a station's server lost, or an apostrophe;
    its other letters may have lost their marks ("Madalina Doro?can" is "Mădălina Doroșcan")."""
    return '^' + ''.join(LOST_LETTER_CLASS if c == '?' else MARKED_LETTERS.get(c) or re.escape(c) for c in text) + '$'


def _with_lost_letters(sent: str, names) -> str:
    """`sent` as the first of `names` (a query's, each matching _lost_letters) writes it, when they all have the same
    letters where `sent` lost one; else `sent`: which it was is not certain."""
    names = list(names[:MAX_LOST_NAMES])
    found = {''.join(c for c, of in zip(name.translate(song_names.CEDILLA).replace('’', "'"), sent) if of == '?').lower()
             for name in names}
    return names[0] if len(found) == 1 else sent


def _restored(title: str, artist_name: Optional[str], sent_title: str = '') -> tuple[str, Optional[str]]:
    """The title and artist with each letter still lost ("Jeanina Iva?cu") as the names we have spell it, and the title
    with the ă, ș and ț its station left out when `sent_title`, as the station sent it, has none ("O noapte sfânt")."""
    if artist_name and '?' in artist_name and len(artist_name) <= MAX_LETTERED_NAME:
        artist_name = _with_lost_letters(artist_name, (
            Artists.objects.filter(name__regex=_lost_letters(artist_name)).annotate(count=Count('songs'))
            .order_by('-count', 'id').values_list('name', flat=True)))
    if '?' in title and len(title) <= MAX_LETTERED_NAME:
        songs = Songs.objects.filter(name__regex=_lost_letters(title)).order_by('id')
        songs = songs.filter(artist__name=artist_name) if artist_name else songs.filter(artist__isnull=True)
        title = _with_lost_letters(title, songs.values_list('name', flat=True))
    if sent_title and not re.search(DROPPABLE_LETTERS, sent_title):
        title = _with_letters_from_songs(title)
    return title, artist_name


def _right_way_round(title: str, artist_name: Optional[str]) -> tuple[str, Optional[str]]:
    """The two swapped back when the title is an artist's name and the artist a title ("Anelise Copil" | "Nu va
    temeți"): the title reads as a name (song_names.reads_as_swapped) that is an artist's, the artist has no other song,
    and we have the song the right way round, or that name sings more songs than other artists' songs are called so."""
    if not artist_name or not song_names.reads_as_swapped(title, artist_name):
        return title, artist_name
    sung = Songs.objects.filter(artist__key=artist_key(title))
    if (not sung.exists() or Songs.objects.filter(artist__key=artist_key(artist_name)).exclude(name=title).exists()):
        return title, artist_name
    if _variant_song(key_of(artist_name, title)) or _named(artist_name, title):
        return artist_name, title
    # Not counted as called so: this very song, whose artist may still be named with its letters lost.
    called_so = (Songs.objects.filter(name=title).exclude(artist__key=artist_key(artist_name))
                 .exclude(artist__name__contains='?').count())
    return (artist_name, title) if sung.count() > called_so else (title, artist_name)


def named(title: Optional[str], artist: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """The title and artist today's naming rules give what a station sent; no title when it names no song."""
    tidy_title, tidy_artist = song_names.tidy(title, artist, is_artist=known_artist)
    if tidy_title and song_names.not_a_song(title, artist, is_artist=known_artist) == song_names.PROGRAMME:
        # A programme's name is no artist's: it leads the title, without the episode's number or date.
        tidy_title = song_names.programme_title(f'{tidy_artist} - {tidy_title}' if tidy_artist else tidy_title)
        tidy_artist = None
    return tidy_title, tidy_artist


def _first_sent(song_id: int) -> Optional[SongVariant]:
    """The first spelling a station sent for the song."""
    return (SongVariant.objects.filter(song_id=song_id, source__in=(SongVariantSource.SCRAPER, SongVariantSource.POD))
            .order_by('created_at', 'pk').first())


def name_again(songs) -> Counter:
    """Each of `songs` named again by today's rules from what a station first sent for it (its first spelling,
    cleaned as on arrival by song_text.clean_song_text): renamed, merged with a song already so named, flagged or
    no longer flagged as not a song, or deleted when it names no song now (a placeholder title: its plays lose
    it, its reviews keep its name). Run after the rules change: manage.py name_songs_again. Counts what changed."""
    from .song_text import clean_song_text
    from .song_thumbnail import clean_song_thumbnail_url
    done = Counter()
    for song_id in list(songs.values_list('pk', flat=True)):
        song = Songs.objects.select_related('artist').filter(pk=song_id).first()
        first = _first_sent(song_id)
        title = clean_song_text(first.raw_name) if first else None
        if song is None or not title:
            continue        # merged earlier in this pass, made before variants, or nothing to name it from
        artist = clean_song_text(first.raw_artist)
        new_title, new_artist = named(title, artist)
        if not new_title:
            _delete(song)
            done['deleted'] += 1
            continue
        reason = song_names.not_a_song(title, first.raw_artist or artist, is_artist=known_artist)
        if song.not_a_song not in (reason, NotASong.MARKED):
            Songs.objects.filter(pk=song.pk).update(not_a_song=reason, lyrics_not_needed=bool(reason))
            done['flagged' if reason else 'a song after all'] += 1
        new_title, new_artist = _right_way_round(*_restored(new_title, new_artist, title))
        if song.name != new_title or artist_key(_artist_name(song)) != artist_key(new_artist):
            rename(song, new_title, new_artist, Sent(source=SongVariantSource.EXISTING))
            done['renamed'] += 1
        elif song.artist and new_artist and (before := song.artist.name) != _named_right(song.artist, new_artist).name:
            done['artist written better'] += 1      # "AURICA MURASAN" as "Aurica Murasan"
        song = Songs.objects.select_related('artist').filter(pk=song_id).first()
        names = (song.name, _artist_name(song)) if song else None
        for raw_name, raw_artist in (SongVariant.objects.filter(song_id=song_id, source__in=(
                SongVariantSource.SCRAPER, SongVariantSource.POD)).values_list('raw_name', 'raw_artist')):
            if song:
                _spelled_better(song, clean_song_text(raw_name), clean_song_text(raw_artist))
        if song and names != (song.name, _artist_name(song)):
            done['written with diacritics'] += 1
        if song and song.thumbnail_url and not clean_song_thumbnail_url(song.thumbnail_url):
            Songs.objects.filter(pk=song.pk).update(thumbnail_url='')     # a file's name, no web address
            done['broken picture dropped'] += 1
    return done


def _delete(song: Songs) -> None:
    """A song that names no song: its reviews keep its name (review_service.rejoin_songs), its plays lose it."""
    Reviews.objects.filter(song=song).update(song_title=song.name, song_artist=_artist_name(song) or '', song=None)
    artist = song.artist
    song.delete()
    _drop_if_unused(artist)


def find_or_create(title: Optional[str], artist: Optional[str], sent: Sent = Sent(),
                   thumbnail_url: Optional[str] = None, dirty_metadata: bool = True) -> Optional[Songs]:
    """The song a station's title and artist name (made when none does), or None when they name none."""
    if song := _variant_song(key_of(title, artist)):
        _spelled_better(song, title, artist)
        return _with_thumbnail(song, thumbnail_url)
    tidy_title, tidy_artist = named(title, artist)
    if not tidy_title:
        return None
    tidy_title, tidy_artist = _right_way_round(*_restored(tidy_title, tidy_artist, title))
    song = _song_for(tidy_title, tidy_artist)
    if song is None and (near := _near(tidy_title, tidy_artist)):
        song, keep = near
        if keep == tidy_title and song.dirty_metadata:     # the station sent the whole title
            song = rename(song, tidy_title, _artist_name(song), sent)
    if song is None:
        defaults = {'dirty_metadata': dirty_metadata, **({'thumbnail_url': thumbnail_url} if thumbnail_url else {})}
        song = _create(tidy_title, tidy_artist, defaults)
        # Flagged by the artist as sent: the station's own name, dropped on arrival, marks its own programmes.
        _flag_not_a_song(song, title, sent.artist or artist)
    remember(song, tidy_title, tidy_artist, sent)
    remember(song, title, artist, sent)
    return _with_thumbnail(song, thumbnail_url)


def _spelled_better(song: Songs, title: Optional[str], artist: Optional[str]) -> None:
    """`song` and its artist written as a station writes them with more diacritics ("E sărbătoare" for "E
    sarbatoare"): keys drop diacritics, so that spelling finds the song by its key. Counted first, so the usual
    play of a song costs nothing. A name an editor wrote stays."""
    better_title = _written_marks(title) > _written_marks(song.name)
    better_artist = bool(artist and song.artist and _diacritics(artist) > _diacritics(song.artist.name))
    if not (better_title or better_artist):
        return
    tidy_title, tidy_artist = named(title, artist)
    if (better_title and tidy_title and _written_marks(tidy_title) > _written_marks(song.name)
            and key_of(tidy_title, None) == key_of(song.name, None) and _stations_spelling(song)
            and not Songs.objects.filter(name=tidy_title, artist_id=song.artist_id).exclude(pk=song.pk).exists()):
        Songs.objects.filter(pk=song.pk).update(name=tidy_title, updated_at=timezone.now())
        song.name = tidy_title
    if better_artist and tidy_artist:
        _named_right(song.artist, tidy_artist)


def _stations_spelling(song: Songs) -> bool:
    """Whether `song` is named as stations named it, not by an editor."""
    return song.dirty_metadata or SongVariant.objects.filter(song=song, name=song.name).exists()


def _near(title: str, artist_name: Optional[str]) -> Optional[tuple[Songs, str]]:
    """The artist's song `title` is one with (a typo, cut short, words added: song_names.one_song), and the title
    to keep; None without one."""
    if not artist_name:
        return None
    artists = Artists.objects.filter(key=artist_key(artist_name)).values_list('pk', flat=True)
    for song_id, name in Songs.objects.filter(artist_id__in=list(artists), not_a_song='').values_list('pk', 'name'):
        if keep := song_names.one_song(name, title):
            return Songs.objects.get(pk=song_id), keep
    return None


def _flag_not_a_song(song: Songs, title: Optional[str], artist: Optional[str]) -> None:
    """Flags a song that is not one, by the title and artist a station sent (song_names.not_a_song): it stays,
    and nothing processes it nor looks it up."""
    if song.not_a_song:
        return
    if reason := song_names.not_a_song(title, artist, is_artist=known_artist):
        song.not_a_song, song.lyrics_not_needed = reason, True
        Songs.objects.filter(pk=song.pk).update(not_a_song=reason, lyrics_not_needed=True)


def current_id(song_id: int) -> int:
    """The song `song_id` is now: itself, or the song it was merged into (SongVariant.merged_song_id), so the
    ids apps, shared links and reviews hold keep working after a merge."""
    if Songs.objects.filter(pk=song_id).exists():
        return song_id
    return SongVariant.objects.filter(merged_song_id=song_id).values_list('song_id', flat=True).first() or song_id


def _recording_rank(recording: Optional[SongRecording]) -> tuple:
    if recording is None:
        return (0,)
    return (1, recording.status == RecordingStatus.DONE, recording.fingerprint is not None,
            recording.processed_at is not None)


def _recording(song: Songs) -> Optional[SongRecording]:
    return SongRecording.objects.filter(song=song).first()


def keeper(one: Songs, other: Songs) -> tuple[Songs, Songs]:
    """(kept, merged): the song with the better recording, then lyrics editors typed, then the older."""
    def rank(song):
        return (_recording_rank(_recording(song)), song_lyrics_versions.editors_lyrics(song), -song.id)
    return (one, other) if rank(one) >= rank(other) else (other, one)


def _move_reviews(duplicate: Songs, into: Songs) -> None:
    taken = set(Reviews.objects.filter(song=into).values_list('station_id', 'ip_address'))
    for review in Reviews.objects.filter(song=duplicate):
        if (review.station_id, review.ip_address) in taken:
            review.delete()
        else:
            Reviews.objects.filter(pk=review.pk).update(song=into)
            taken.add((review.station_id, review.ip_address))


def _move_recording(duplicate: Songs, into: Songs) -> None:
    theirs, ours = _recording(duplicate), _recording(into)
    if theirs is None:
        return
    if _recording_rank(theirs) > _recording_rank(ours):
        if ours is not None:
            ours.delete()
        SongRecording.objects.filter(pk=theirs.pk).update(song=into)
    else:
        theirs.delete()


@transaction.atomic
def merge(duplicate: Songs, into: Songs) -> Songs:
    """`duplicate` becomes a spelling of `into`: its plays, reviews, lyrics, recording, categories and
    variants go to `into`, and it is deleted. Returns `into`."""
    if duplicate.pk == into.pk:
        return into
    list(Songs.objects.select_for_update().filter(pk__in=[duplicate.pk, into.pk]).order_by('pk'))
    logger.info('Song %s %r merged into song %s %r', duplicate.pk, str(duplicate), into.pk, str(into))
    SongVariant.objects.filter(song=duplicate).update(song=into)
    remember(into, duplicate.name, _artist_name(duplicate), Sent(source=SongVariantSource.EXISTING))
    # Which song each spelling was: what a merge did can be read back, and undone by hand.
    SongVariant.objects.filter(key=key_of(duplicate.name, _artist_name(duplicate)), song=into,
                               merged_song_id__isnull=True).update(merged_song_id=duplicate.pk)
    StationsNowPlayingHistory.objects.filter(song=duplicate).update(song=into)
    StationsNowPlaying.objects.filter(song=duplicate).update(song=into)
    _move_reviews(duplicate, into)
    kept_sources = set(SongLyricsVersion.objects.filter(song=into).values_list('source', flat=True))
    SongLyricsVersion.objects.filter(song=duplicate).exclude(source__in=kept_sources).update(song=into)
    _move_recording(duplicate, into)
    if not into.categories.exists():
        into.categories.set(duplicate.categories.all())
    changed = []
    # "E sarbatoare" merged with "E sărbătoare": the song keeps the better spelled name.
    if (_diacritics(duplicate.name) > _diacritics(into.name) and key_of(duplicate.name, None) == key_of(into.name, None)
            and not Songs.objects.filter(name=duplicate.name, artist_id=into.artist_id).exclude(
                pk__in=[into.pk, duplicate.pk]).exists()):
        into.name = duplicate.name
        changed.append('name')
    for field in ('thumbnail_url', 'resurse_crestine_url'):
        if not getattr(into, field) and getattr(duplicate, field):
            setattr(into, field, getattr(duplicate, field))
            changed.append(field)
    if song_lyrics_versions.editors_lyrics(duplicate) and not into.has_lyrics:
        into.lyrics, into.synced_lyrics, into.lyrics_source = (duplicate.lyrics, duplicate.synced_lyrics,
                                                               duplicate.lyrics_source)
        changed += ['lyrics', 'synced_lyrics', 'lyrics_source']
    artist = duplicate.artist
    duplicate.delete()      # first: `into` may take its name
    if changed:
        into.save(update_fields=[*changed, 'updated_at'])
    if artist is not None and artist.pk != into.artist_id:
        _drop_if_unused(artist)
    into.refresh_from_db()
    song_lyrics_versions.choose(into)
    on_demand.upsert(Songs.objects.filter(pk=into.pk))
    return into


@transaction.atomic
def rename(song: Songs, title: str, artist_name: Optional[str], sent: Sent) -> Songs:
    """The song's real title and artist; a song already called that, or written so, is merged with it
    (keeper). Returns the song kept."""
    remember(song, song.name, _artist_name(song), Sent(source=SongVariantSource.EXISTING))
    # The artist as it will be saved: written another way ("&" for "și"), it is an artist we have (its key).
    artist = _artist(artist_name, dirty_metadata=False, spelled_right=sent.source == SongVariantSource.WORKER)
    named = _titled(title, artist)
    other = named if named is not None and named.pk != song.pk else _variant_song(key_of(title, artist_name))
    if other is not None and other.pk != song.pk:
        kept, merged = keeper(song, other)
        song = merge(merged, kept)
        # The merge deletes an artist no song names any more: the one found may have gone with the duplicate.
        artist = _artist(artist_name, dirty_metadata=False, spelled_right=sent.source == SongVariantSource.WORKER)
    named = _titled(title, artist)
    if (song.name, song.artist_id) != (title, artist.pk if artist else None) and (named is None or named.pk == song.pk):
        before = song.artist
        song.name, song.artist = title, artist
        song.save(update_fields=['name', 'artist', 'updated_at'])
        if before is not None and before.pk != (song.artist_id or 0):
            _drop_if_unused(before)
    elif artist is not None and artist.pk != song.artist_id:
        _drop_if_unused(artist)     # made for a name the song did not take
    remember(song, title, artist_name, sent)
    return song


def _titled(title: str, artist: Optional[Artists]) -> Optional[Songs]:
    """The song of this artist (the row, not its name) with this title."""
    songs = Songs.objects.filter(name=title)
    return (songs.filter(artist=artist) if artist else songs.filter(artist__isnull=True)).first()


def upsert(limit: int = BATCH) -> int:
    """Makes the artists of up to `limit` artist keys one each (upsert_artists), then puts right up to
    `limit` songs made before variants, merging each into the song its key names; returns how many songs
    and artists were seen. Run one at a time (tasks/dedupe_songs.py)."""
    artists = upsert_artists(limit)
    songs = list(Songs.objects.filter(~Exists(SongVariant.objects.filter(song=OuterRef('pk'))))
                 .select_related('artist').order_by('id')[:limit])
    for song in songs:
        if not Songs.objects.filter(pk=song.pk).exists():
            continue    # merged into an earlier one of this batch
        try:
            _put_right(song)
        except Exception:  # noqa: BLE001 - one song's trouble must not stop the backlog for good
            logger.exception('Song %s %r could not be put right: left as it is', song.pk, str(song))
            _seen(song)
    if artists or songs:
        return artists + len(songs)
    # The backlog done: a batch of artists' near-duplicates, and once a day artists written two ways (how many
    # were merged: 0 once nothing is left to merge).
    return merge_near_duplicates() + merge_artist_spellings() + merge_lead_artists() + restore_lost_letters()


def restore_lost_letters() -> int:
    """Once a day: the songs whose title or artist still holds a letter a station's server lost ("VestiČ?i azi
    pretutindeni", "Nu va teme?i") are named again by today's rules, from what the station first sent, else from their
    name, when that leaves fewer lost. New words and names we learn since tell more of them. Returns how many were."""
    if not cache.add(LOST_LETTERS_DONE, True, ARTIST_SPELLINGS_SECONDS):
        return 0
    songs = Songs.objects.filter(Q(name__regex=LOST_IN_TITLE) | Q(artist__name__regex=LOST_IN_ARTIST)).order_by('pk')
    restored = 0
    for song_id in list(songs.values_list('pk', flat=True)):
        try:
            restored += _restore_lost_letters(song_id)
        except Exception:  # noqa: BLE001 - one song's trouble must not stop the pass
            logger.exception("Song %s's lost letters could not be restored", song_id)
    return restored


def _restore_lost_letters(song_id: int) -> bool:
    from .song_text import clean_song_text
    song = Songs.objects.select_related('artist').filter(pk=song_id).first()
    if song is None:
        return False    # merged earlier in this pass
    now = song.name, _artist_name(song)
    first = _first_sent(song_id)
    for title, artist in ([(clean_song_text(first.raw_name), clean_song_text(first.raw_artist))] if first else []) + [now]:
        new_title, new_artist = named(title, artist)
        if not new_title:
            continue
        new_title, new_artist = _right_way_round(*_restored(new_title, new_artist, title))
        if song_names.lost_letters(new_title, new_artist) < song_names.lost_letters(*now):
            rename(song, new_title, new_artist, Sent(source=SongVariantSource.EXISTING))
            return True
    return False


def merge_near_duplicates(limit: int = NEAR_ARTISTS) -> int:
    """Up to `limit` artists, after the last one seen (then from the first again): each artist's titles that
    are one song (song_names.one_song) are merged, under the title to keep. Returns how many were merged."""
    after = cache.get(NEAR_CURSOR) or 0
    artists = list(Artists.objects.filter(pk__gt=after).order_by('pk').values_list('pk', flat=True)[:limit])
    cache.set(NEAR_CURSOR, artists[-1] if len(artists) == limit else 0, None)
    merged = 0
    for artist_id in artists:
        try:
            merged += _merge_near(artist_id)
        except Exception:  # noqa: BLE001 - one artist's trouble must not stop the pass
            logger.exception("Artist %s's near-duplicate titles could not be merged", artist_id)
    return merged


def _merge_near(artist_id: int) -> int:
    songs = sorted(Songs.objects.filter(artist_id=artist_id, not_a_song=''),
                   key=lambda song: song_names.title_words(song.name))
    gone: set[int] = set()
    for index, song in enumerate(songs):
        for other in songs[index + 1:index + 1 + NEAR_WINDOW]:
            if song.pk in gone or other.pk in gone or not (keep := song_names.one_song(song.name, other.name)):
                continue
            kept, merged = keeper(song, other)
            gone.add(merged.pk)
            kept = merge(merged, kept)
            if (kept.name != keep and kept.dirty_metadata
                    and not Songs.objects.filter(name=keep, artist_id=artist_id).exists()):
                kept.name = keep
                kept.save(update_fields=['name', 'updated_at'])
                remember(kept, keep, _artist_name(kept), Sent(source=SongVariantSource.EXISTING))
    return len(gone)


def merge_lead_artists() -> int:
    """Once a day: a song credited to an artist and, under the same title, to that artist with others after it
    ("Adi Hentea" and "Adi Hentea, Patrick Stepan & Friends", "Wonder Kids" and "Wonder Kids Choir") is one song,
    the lead artist's. The lead's name has two words or more ("Andreea" may be anyone's) and starts the other's
    ("Ramona Lup" does not lead "Catalin si Ramona Lup"). Returns how many songs were merged."""
    if not cache.add(LEAD_ARTISTS_DONE, True, ARTIST_SPELLINGS_SECONDS):
        return 0
    by_words: dict[tuple, int] = {}
    for pk, name in Artists.objects.order_by('id').values_list('pk', 'name'):
        by_words.setdefault(tuple(w for w in _words(name) if w not in CONNECTORS), pk)
    merged = 0
    for words, pk in list(by_words.items()):
        lead = next((by_words[words[:count]] for count in range(len(words) - 1, 1, -1) if words[:count] in by_words),
                    None)
        if lead and lead != pk:
            merged += _merge_into_lead(pk, lead)
    return merged


def _merge_into_lead(artist_id: int, lead_id: int) -> int:
    lead_songs = {tuple(song_names.title_words(name)): song_id for song_id, name
                  in Songs.objects.filter(artist_id=lead_id, not_a_song='').values_list('pk', 'name')}
    merged = 0
    for song in Songs.objects.filter(artist_id=artist_id, not_a_song=''):
        if into := lead_songs.get(tuple(song_names.title_words(song.name))):
            merge(song, Songs.objects.get(pk=into))
            merged += 1
    if merged:
        _drop_if_unused(Artists.objects.filter(pk=artist_id).first())
    return merged


def merge_artist_spellings() -> int:
    """Once a day: two artists whose keys are this alike (ALIKE_ARTISTS, the same numbers) and who have a song
    of the same title are one artist written two ways ("Mihaela Smalberger", "Mihaela Smalbergher"): merged into
    the better (_artist_rank). Returns how many were merged."""
    if not cache.add(ARTIST_SPELLINGS_DONE, True, ARTIST_SPELLINGS_SECONDS):
        return 0
    titles: dict[int, set] = defaultdict(set)
    for artist_id, name in (Songs.objects.filter(artist__isnull=False, not_a_song='')
                            .values_list('artist_id', 'name').iterator()):
        titles[artist_id].add(' '.join(song_names.title_words(name)))
    blocks: dict[str, list] = defaultdict(list)
    for pk, key in Artists.objects.filter(pk__in=list(titles)).values_list('pk', 'key'):
        if len(titles[pk]) >= 2 and len(key) >= 3 and not re.search(r'\d', key):
            blocks[key[:3]].append((key, pk))
    merged = 0
    for block in blocks.values():
        block.sort()
        for index, (key, pk) in enumerate(block):
            for other_key, other_pk in block[index + 1:index + 30]:
                if not (titles[pk] & titles[other_pk]
                        and difflib.SequenceMatcher(None, key, other_key).ratio() >= ALIKE_ARTISTS):
                    continue
                pair = list(Artists.objects.filter(pk__in=[pk, other_pk]))
                if len(pair) == 2:
                    better, worse = sorted(pair, key=_artist_rank, reverse=True)
                    merge_artists(worse, better)
                    titles[better.pk] |= titles.pop(worse.pk, set())
                    merged += 1
    return merged


def _seen(song: Songs) -> None:
    """A variant of its own for a song the backlog cannot key (no title a key can hold: a date, a time; or its
    putting right failed), so it is not seen again."""
    if not SongVariant.objects.filter(song=song).exists():
        artist = _artist_name(song) or ''
        SongVariant.objects.get_or_create(key=f'#{song.pk}', defaults={
            'song': song, 'name': song.name, 'artist_name': artist, 'raw_name': song.name, 'raw_artist': artist,
            'source': SongVariantSource.EXISTING})


@transaction.atomic
def _put_right(song: Songs) -> None:
    artist = _artist_name(song)
    existing = Sent(name=song.name, artist=artist or '', source=SongVariantSource.EXISTING)
    title, tidy_artist = song_names.tidy(song.name, artist, is_artist=known_artist)
    if title:
        title, tidy_artist = _restored(title, tidy_artist, song.name)
    if not title:
        remember(song, song.name, artist, existing)
        _seen(song)
        return
    original = song.pk
    for key in (key_of(title, tidy_artist), key_of(song.name, artist)):
        other = _variant_song(key)
        if other is not None and other.pk != song.pk:
            kept, merged = keeper(song, other)
            song = merge(merged, kept)
    # Renamed only when it is the song kept: another kept keeps its name (or takes a better spelled one, merge).
    if song.pk == original and (title, tidy_artist) != (song.name, _artist_name(song)):
        song = rename(song, title, tidy_artist, existing)
    remember(song, title, tidy_artist, existing)
    remember(song, song.name, _artist_name(song), existing)
    _flag_not_a_song(song, existing.name, existing.artist)
