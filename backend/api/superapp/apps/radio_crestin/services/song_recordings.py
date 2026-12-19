"""The lyrics worker's queue of songs, and what it sends back (`SongRecording`).

- `enqueue`: every 10 minutes (tasks/queue_song_recordings.py), the songs played this week that
  the worker has not seen join the queue, most played first.
- `claim`: a worker takes a few songs and holds them for `LEASE`; one it does not finish in time
  goes back to the queue. Several workers can claim at once (SKIP LOCKED).
- `upsert`: a worker's result for one song: the YouTube match and its channel, the files it stored,
  the recording's fingerprint, the lyrics from each source (the song then shows the best), and what
  the song is like (`details`); a song no editor gave categories gets those the worker found fitting.
  `retry` puts the song back in the queue without using an attempt (YouTube refused the worker),
  up to MAX_REFUSALS times in a row; then it counts as a failure, so it waits and uses up attempts.
- `reprocess`: an editor asks the worker to transcribe a song's lyrics itself.
- Duplicates cost nothing more once found: a song whose YouTube upload another song's recording already
  is (`recorded_by`) comes back as `duplicate` and is merged into it before anything is downloaded; two
  songs a worker processed at once with the same upload are merged when the second finishes; and the
  song takes the real title and artist the worker's model gave it (`details`), merged with a song
  already called so (services/song_variants.py). Only a cleanup of what the station sent is taken: every
  word of the new title and artist must be in the station's own title and artist (an upload's title and
  channel are anyone's to write), and a song an editor renamed keeps its name.

The worker's API (views/lyrics_worker_api.py) and its code (backend/lyrics_worker/) say how they
are called.
"""
import base64
import binascii
import json
import re
from datetime import timedelta
from urllib.parse import urlsplit

from django.db import transaction
from django.db.models import Count, F, Q
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from ..models import (
    ContentCategory, LyricsSource, RecordingStatus, SongRecording, Songs, SongVariantSource, StationsNowPlayingHistory,
    YoutubeChannel, YoutubeKind,
)
from . import on_demand, song_lyrics_versions, song_variants

LEASE = timedelta(minutes=30)
MAX_ATTEMPTS = 3
# YouTube refusals in a row that give the song its attempt back: a refusal the worker misreads
# (a song's own error) must not keep it in the queue for ever.
MAX_REFUSALS = 10
RETRY_FAILED_AFTER = timedelta(hours=6)
# A song played this recently joins the queue.
QUEUE_PLAYED_WITHIN = timedelta(days=7)
QUEUE_BATCH = 5000
WORKER_SOURCES = (LyricsSource.RESURSE_CRESTINE, LyricsSource.AI, LyricsSource.YOUTUBE, LyricsSource.LRCLIB)
RETRY = 'retry'
RESURSE_CRESTINE_PAGE = re.compile(r'https://www\.resursecrestine\.ro/cantece/\d{1,10}/[a-z0-9-]{1,300}')
DUPLICATE = 'duplicate'
RENAMED_KINDS = ('song', 'instrumental')
FINISHED = {RecordingStatus.DONE, RecordingStatus.NO_MATCH, RecordingStatus.NOT_A_SONG, RecordingStatus.FAILED}
AUDIO_DIR = 'recordings/audio/'
# What a YouTube channel's id, link and picture may be: the admin shows them.
CHANNEL_ID = re.compile(r'[A-Za-z0-9_-]{1,64}')
YOUTUBE_HOSTS = ('youtube.com',)
PICTURE_HOSTS = ('ytimg.com', 'ggpht.com', 'googleusercontent.com')
COVER_DIR = 'recordings/covers/'
# A worker's description of a song is a few hundred bytes; anything this large is not one.
MAX_DETAILS_BYTES = 20_000
MAX_TRANSCRIPT_BYTES = 300_000
SECTION_KINDS = ('verse', 'pre_chorus', 'chorus', 'bridge', 'intro', 'outro', 'spoken')
MAX_SECTIONS = 200
MAX_TIMED_WORDS = 5000


class ResultRefused(Exception):
    """The result cannot be applied (not this worker's song any more, or malformed)."""


def enqueue(limit: int = QUEUE_BATCH) -> int:
    """Queues up to `limit` songs played this week that are not queued yet, most played first.
    A play is a song start: listener-count rows repeat it."""
    plays = (StationsNowPlayingHistory.objects
             .filter(timestamp__gte=timezone.now() - QUEUE_PLAYED_WITHIN, song__isnull=False,
                     song__recording__isnull=True, song__lyrics_not_needed=False, song__artist__isnull=False)
             .values('song_id')
             .annotate(plays=Count(Coalesce('song_started_at', 'timestamp'), distinct=True))
             .order_by('-plays')[:limit])
    queued = SongRecording.objects.bulk_create(
        [SongRecording(song_id=row['song_id'], priority=row['plays']) for row in plays], ignore_conflicts=True)
    return len(queued)


def _due() -> list[Q]:
    """What a worker may take, in the order it takes it."""
    now = timezone.now()
    free = ~Q(status=RecordingStatus.PROCESSING) | Q(leased_until__lt=now)
    return [
        Q(reprocess=True) & free,
        Q(status=RecordingStatus.PENDING),
        Q(status=RecordingStatus.PROCESSING, leased_until__lt=now, attempts__lt=MAX_ATTEMPTS),
        Q(status=RecordingStatus.FAILED, attempts__lt=MAX_ATTEMPTS, updated_at__lt=now - RETRY_FAILED_AFTER),
    ]


def claim(worker: str, limit: int) -> list[SongRecording]:
    """Up to `limit` songs for `worker`, held for LEASE."""
    ids: list[int] = []
    with transaction.atomic():
        for condition in _due():
            if len(ids) >= limit:
                break
            ids += (SongRecording.objects.filter(condition).exclude(id__in=ids)
                    .select_for_update(skip_locked=True).order_by('-priority', '-id')
                    .values_list('id', flat=True)[:limit - len(ids)])
        SongRecording.objects.filter(id__in=ids).update(
            status=RecordingStatus.PROCESSING, leased_by=worker, leased_until=timezone.now() + LEASE,
            attempts=F('attempts') + 1)
    return list(SongRecording.objects.filter(id__in=ids).select_related('song__artist').order_by('-priority', '-id'))


def reprocess(songs) -> int:
    """Asks the worker to transcribe these songs' lyrics itself; returns how many were asked."""
    asked = 0
    for song in songs:
        _, created = SongRecording.objects.get_or_create(song=song, defaults={'reprocess': True, 'priority': 1 << 20})
        if not created:
            SongRecording.objects.filter(song=song).update(reprocess=True, attempts=0, refusals=0)
        asked += 1
    return asked


def safe_url(value, hosts: tuple[str, ...]) -> str:
    """`value` when it is an https URL on one of `hosts` (or their subdomains), else '': the
    admin shows these as links and pictures."""
    url = str(value or '').strip()
    try:
        parsed = urlsplit(url)
    except ValueError:
        return ''
    host = (parsed.hostname or '').lower()
    if parsed.scheme != 'https' or not any(host == h or host.endswith('.' + h) for h in hosts):
        return ''
    return url


def _channel(data: dict) -> YoutubeChannel | None:
    channel_id = str((data or {}).get('id') or '').strip()
    if not channel_id or not CHANNEL_ID.fullmatch(channel_id):
        return None
    fields = {
        'title': str(data.get('title') or '')[:1000],
        'handle': str(data.get('handle') or '')[:128],
        'url': safe_url(data.get('url'), YOUTUBE_HOSTS)[:512],
        'thumbnail_url': safe_url(data.get('thumbnail_url'), PICTURE_HOSTS)[:1024],
    }
    channel, created = YoutubeChannel.objects.get_or_create(channel_id=channel_id, defaults=fields)
    changed = {field: value for field, value in fields.items() if value and getattr(channel, field) != value}
    if not created and changed:
        YoutubeChannel.objects.filter(pk=channel.pk).update(**changed, updated_at=timezone.now())
    return channel


def _stored_name(name: str, directory: str, song: Songs) -> str:
    """A file name the worker uploaded for this song (from `upload_name`), or ''."""
    if not name:
        return ''
    if not name.startswith(f'{directory}{song.id}-') or '..' in name or len(name) > 255:
        raise ResultRefused(f'{name!r} is not a file of song {song.id}')
    return name


def upload_name(song: Songs, kind: str, video_id: str, extension: str) -> str:
    """Where the worker uploads a song's audio or cover."""
    directory = {'audio': AUDIO_DIR, 'cover': COVER_DIR}[kind]
    safe_video = ''.join(c for c in video_id if c.isalnum() or c in '-_')[:16] or 'file'
    safe_extension = ''.join(c for c in extension.lower() if c.isalnum())[:5] or 'bin'
    return f'{directory}{song.id}-{safe_video}.{safe_extension}'


def _fingerprint(data: dict) -> tuple[bytes, float, float, float | None] | None:
    if not data:
        return None
    try:
        items = base64.b64decode(data['items'], validate=True)
        item_seconds, delay_seconds = float(data['item_seconds']), float(data['delay_seconds'])
        sound_start = data.get('sound_start_seconds')
        sound_start = None if sound_start is None else float(sound_start)
    except (KeyError, TypeError, ValueError, binascii.Error) as error:
        raise ResultRefused(f'bad fingerprint: {error}') from error
    if len(items) % 4 or not 0.05 < item_seconds < 0.5 or (sound_start is not None and not 0 <= sound_start < 600):
        raise ResultRefused('bad fingerprint')
    return items, item_seconds, delay_seconds, sound_start


def _store_lyrics(song: Songs, versions: list[dict]) -> None:
    for version in versions or []:
        source = version.get('source')
        if source not in WORKER_SOURCES:
            raise ResultRefused(f'unknown lyrics source {source!r}')
        song_lyrics_versions.upsert(
            song, source,
            lyrics=version.get('lyrics') or '', synced_lyrics=version.get('synced_lyrics') or '',
            synced_to_recording=bool(version.get('synced_to_recording')),
            matches_audio=version.get('matches_audio'),
            audio_similarity=version.get('audio_similarity'),
            language=str(version.get('language') or '')[:8],
            external_id=str(version.get('external_id') or '')[:64],
            sections=_sections(version.get('sections')),
            word_times=_word_times(version.get('word_times')),
        )


def _word_times(value) -> list:
    """Each timed line's words, [[word, start, end], ...] per line, times in seconds or null; [] when not that."""
    if not isinstance(value, list):
        return []

    def time(t) -> bool:
        return t is None or (type(t) in (int, float) and 0 <= t < 36_000)

    words = [word for line in value if isinstance(line, list) for word in line]
    if len(words) > MAX_TIMED_WORDS or not all(isinstance(line, list) for line in value) or not all(
            isinstance(word, list) and len(word) == 3 and isinstance(word[0], str) and len(word[0]) <= 100
            and time(word[1]) and time(word[2]) for word in words):
        return []
    return value


def _sections(value) -> list[dict]:
    """A song's parts as the worker named them, when they cover lines 1 to N in order."""
    if not isinstance(value, list) or len(value) > MAX_SECTIONS:
        return []
    sections, expected = [], 1
    for part in value:
        first, last = (part.get('first'), part.get('last')) if isinstance(part, dict) else (None, None)
        if part.get('kind') not in SECTION_KINDS or first != expected or type(last) is not int or last < first:
            return []
        sections.append({'kind': part['kind'], 'first': first, 'last': last})
        expected = last + 1
    return sections


def _transcript(value) -> dict:
    """The worker's transcript of the upload, when it is one: text, language, model, video id and words."""
    if not (isinstance(value, dict) and isinstance(value.get('text'), str) and isinstance(value.get('words'), list)
            and all(isinstance(value.get(key), str) for key in ('video_id', 'model', 'language'))):
        return {}
    try:
        return value if len(json.dumps(value)) <= MAX_TRANSCRIPT_BYTES else {}
    except (TypeError, ValueError):
        return {}


@transaction.atomic
def upsert(song_id: int, worker: str, result: dict) -> SongRecording:
    """Applies `worker`'s result for the song; ResultRefused when it may not."""
    recording = SongRecording.objects.select_for_update().select_related('song').filter(song_id=song_id).first()
    if recording is None or recording.leased_by != worker or recording.status != RecordingStatus.PROCESSING:
        raise ResultRefused(f'song {song_id} is not held by {worker!r}')
    status = result.get('status')
    if status == RETRY:
        return _refused(recording, str(result.get('error') or ''))
    if status == DUPLICATE:
        return _duplicate(recording, str((result.get('youtube') or {}).get('video_id') or ''))
    if status not in FINISHED:
        raise ResultRefused(f'unknown status {status!r}')
    song = recording.song

    youtube = result.get('youtube') or {}
    if youtube.get('video_id'):
        kind = youtube.get('kind', '')
        recording.youtube_video_id = str(youtube['video_id'])[:16]
        recording.youtube_kind = kind if kind in YoutubeKind.values else ''
        recording.youtube_title = str(youtube.get('title') or '')[:1000]
        recording.duration_seconds = youtube.get('duration_seconds')
        recording.match_confidence = youtube.get('confidence')
        recording.match_reason = str(youtube.get('reason') or '')[:2000]
        recording.channel = _channel(youtube.get('channel'))
    if audio := _stored_name(result.get('audio', ''), AUDIO_DIR, song):
        recording.audio.name = audio
    if cover := _stored_name(result.get('cover', ''), COVER_DIR, song):
        recording.cover.name = cover
    if fingerprint := _fingerprint(result.get('fingerprint')):
        (recording.fingerprint, recording.fingerprint_item_seconds,
         recording.fingerprint_delay_seconds, recording.fingerprint_sound_start_seconds) = fingerprint
        recording.fingerprint_indexed_at = None     # into the index again (services/fingerprint_index.py)
    if result.get('lrclib_published'):
        recording.lrclib_published_at = timezone.now()
    if transcript := _transcript(result.get('transcript')):
        recording.transcript = transcript
    if details := _details(result.get('details')):
        recording.details = details
        _categorize(song, details.get('categories'))
    if (page := _resurse_crestine_url(result.get('resurse_crestine'))) and page != song.resurse_crestine_url:
        song.resurse_crestine_url = page
        song.save(update_fields=['resurse_crestine_url', 'updated_at'])

    if status == RecordingStatus.NOT_A_SONG and not song.lyrics_not_needed:
        song.lyrics_not_needed = True
        song.save(update_fields=['lyrics_not_needed', 'updated_at'])
    _store_lyrics(song, result.get('lyrics'))

    recording.status = status
    recording.refusals = 0
    recording.error = str(result.get('error') or '')[:5000]
    recording.processed_at = timezone.now()
    recording.leased_by, recording.leased_until = '', None
    if status != RecordingStatus.FAILED:
        recording.reprocess = False
    recording.save()
    on_demand.upsert(Songs.objects.filter(pk=song.pk))
    if status == RecordingStatus.DONE:
        return _deduplicated(recording, _details(result.get('details')))
    return recording


def recorded_by(video_id: str, song_id: int) -> int | None:
    """The other song whose finished recording is this YouTube upload."""
    if not video_id:
        return None
    return (SongRecording.objects.filter(youtube_video_id=video_id, status=RecordingStatus.DONE)
            .exclude(song_id=song_id).order_by('id').values_list('song_id', flat=True).first())


def _duplicate(recording: SongRecording, video_id: str) -> SongRecording:
    """The worker's song is another's (the same upload): merged into it, nothing downloaded."""
    other = recorded_by(video_id, recording.song_id)
    if other is None:
        raise ResultRefused(f'no other song has {video_id!r}')
    kept = song_variants.merge(recording.song, Songs.objects.get(pk=other))
    return SongRecording.objects.get(song=kept)


def _words(*texts) -> set[str]:
    return set(song_variants._words(' '.join(text or '' for text in texts)))


def _renamable(song: Songs, title: str, artist: str) -> bool:
    """Whether the model's title and artist only clean up what the station sent (its spellings, order,
    diacritics; words dropped, none added), on a song no editor renamed."""
    station = _words(song.name, song.artist.name if song.artist else '')
    return (bool(_words(title)) and _words(title) <= station and _words(artist) <= station
            and not song.variants.filter(source=SongVariantSource.EDITOR).exists())


def _deduplicated(recording: SongRecording, details: dict) -> SongRecording:
    """A song another song's recording already is merges with it; then the song takes its real name."""
    song = recording.song
    if other := recorded_by(recording.youtube_video_id, song.pk):
        kept, merged = song_variants.keeper(song, Songs.objects.get(pk=other))
        song = song_variants.merge(merged, kept)
    title, artist = str(details.get('title') or '').strip(), str(details.get('artist') or '').strip()
    if title and details.get('kind') in RENAMED_KINDS and _renamable(song, title, artist):
        song = song_variants.rename(song, title, artist or None,
                                    song_variants.Sent(source=SongVariantSource.WORKER))
    return SongRecording.objects.get(song=song)


def _resurse_crestine_url(value) -> str:
    """The song's page at Resurse Creștine the worker found, when it is one."""
    url = str((value or {}).get('url') or '') if isinstance(value, dict) else ''
    return url if RESURSE_CRESTINE_PAGE.fullmatch(url) else ''


def _details(value) -> dict:
    """The worker's description of the song, when it is one."""
    if not isinstance(value, dict):
        return {}
    try:
        return value if len(json.dumps(value)) <= MAX_DETAILS_BYTES else {}
    except (TypeError, ValueError):
        return {}


def _categorize(song: Songs, slugs) -> None:
    """The categories the worker found fitting, for a song that has none (an editor's stay)."""
    if not isinstance(slugs, list) or not slugs or song.categories.exists():
        return
    song.categories.set(ContentCategory.objects.filter(slug__in=[str(slug) for slug in slugs]))


def worker_categories() -> list[dict]:
    """The categories a worker may give songs, each with what fits it."""
    return list(ContentCategory.objects.order_by('ordering', 'name').values('slug', 'name', 'description'))


def _refused(recording: SongRecording, error: str) -> SongRecording:
    """YouTube refused the worker this song: back to the queue with the attempt its claim used
    given back, or, after MAX_REFUSALS in a row, a failure."""
    now = timezone.now()
    common = {'leased_by': '', 'leased_until': None, 'error': error[:5000], 'updated_at': now}
    if recording.refusals + 1 < MAX_REFUSALS:
        SongRecording.objects.filter(pk=recording.pk).update(
            status=RecordingStatus.PENDING, attempts=Greatest(F('attempts') - 1, 0),
            refusals=F('refusals') + 1, **common)
    else:
        SongRecording.objects.filter(pk=recording.pk).update(
            status=RecordingStatus.FAILED, refusals=0, processed_at=now, **common)
    recording.refresh_from_db()
    return recording


YOUTUBE_VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')


def youtube_url(song) -> Optional[str]:
    """The song's own video on YouTube: the one an editor set on the song, else its recording's once the lyrics
    worker found and processed it; None before. Reads the song's recording as loaded with it
    (select_related('recording')): no query when it was."""
    if getattr(song, 'youtube_url', ''):
        return song.youtube_url
    try:
        recording = song.recording
    except SongRecording.DoesNotExist:
        return None
    video_id = recording.youtube_video_id or ''
    if recording.status != RecordingStatus.DONE or not YOUTUBE_VIDEO_ID.fullmatch(video_id):
        return None
    return f'https://www.youtube.com/watch?v={video_id}'


def worker_task(recording: SongRecording, audio_url: str = '', categories: list[dict] = ()) -> dict:
    """What a worker gets for a claimed song; `categories`: worker_categories()."""
    song = recording.song
    return {
        'song_id': song.id,
        'title': song.name,
        'artist': song.artist.name if song.artist else '',
        'attempt': recording.attempts,
        'reprocess': recording.reprocess,
        'editors_lyrics': song_lyrics_versions.editors_lyrics(song),
        'youtube_video_id': recording.youtube_video_id,
        'duration_seconds': recording.duration_seconds,
        'audio_url': audio_url,
        'categories': list(categories),
        # The upload's transcript, reused when the worker lands on the same one (not paid for again).
        'transcript': recording.transcript or None,
    }
