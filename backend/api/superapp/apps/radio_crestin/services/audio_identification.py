"""Which song a station plays, from its audio alone, where the station's own metadata is missing or stale.

Every streaming pod sends an identification window (its newest ~20 s of audio, fingerprinted:
streaming/live_streaming/scripts/audio_signature.py) every `identify_in` seconds this answers:
CHECK_SECONDS while the station's metadata is fine, IDENTIFY_SECONDS while it is not. Metadata is not
fine when the station shows no song, or a song for longer than its recording lasts (STALE_GRACE more;
STALE_WITHOUT_LENGTH for a song without a recording). On December 8, 2026, 8 of 70 stations had shown
no song for weeks, and one the same song for 4.5 days.

For such a station each window is first placed on the recording identified before: still heard, it
confirms the play (`heard_at`) and, 100 s after the first, measures the rate the station plays it at
(audio_sync). Otherwise the window is looked up by its sound (fingerprint_index) and the best candidates
are checked bit by bit (fingerprint_match.placed): the one that clearly matches becomes the station's
now playing, with when 0:00 of its recording played, so the apps show its title and time its lyrics.
Its history row is dated as any report is (at most 45 s back: history_timeline); `audio_started_at`
and `recording_started_at` hold the exact times.

The station's own reports go on (pods, scrapers). While the audio holds the station
(`raw_data.source == 'audio'`), a report with no title or with the stale one changes nothing (`holds`);
a new title is the station's metadata back, and takes over. A song not heard for HOLD is no longer shown.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from django.db import transaction

from ..models import SongRecording, Stations, StationsNowPlaying, StationsNowPlayingHistory
from . import audio_sync, fingerprint_index, fingerprint_match
from .history_timeline import stamp_history_row

CHECK_SECONDS = 300
IDENTIFY_SECONDS = 20
STALE_GRACE = timedelta(minutes=2)
STALE_WITHOUT_LENGTH = timedelta(minutes=20)
HOLD = timedelta(seconds=60)
SOURCE = 'audio'
# `timestamp_source` of the rows an identification adds.
TIMESTAMP_SOURCE = 'audio_id'
# A candidate's place is checked this many items around where its votes put it.
CANDIDATE_SEARCH_ITEMS = 2 * fingerprint_index.VOTE_STEP
# The song identified before is looked for this far around where it should be (a station playing it
# a little faster drifts ~2 s in 5 minutes).
CONFIRM_SEARCH = timedelta(seconds=10)


@dataclass(frozen=True)
class Identified:
    recording: SongRecording
    place: audio_sync.Place


def _source(now_playing: Optional[dict]) -> Optional[str]:
    return ((now_playing or {}).get('raw_data') or {}).get('source')


def _heard_at(now_playing: dict) -> Optional[datetime]:
    value = (now_playing.get('raw_data') or {}).get('heard_at')
    return datetime.fromisoformat(value) if value else None


def needs_identification(now_playing: Optional[dict], now: datetime) -> bool:
    """Whether the station's metadata is missing or stale (or the audio already holds it)."""
    if now_playing is None or now_playing['song_id'] is None or _source(now_playing) == SOURCE:
        return True
    length = (SongRecording.objects.filter(song_id=now_playing['song_id'])
              .values_list('duration_seconds', flat=True).first())
    limit = timedelta(seconds=length) + STALE_GRACE if length else STALE_WITHOUT_LENGTH
    return now - now_playing['timestamp'] > limit


def holds(previous: Optional[dict], reported_song_id: Optional[int], now: datetime) -> bool:
    """Whether a metadata report of `reported_song_id` leaves the station's now playing to the audio:
    it brings no new title (none, the stale one, or the identified song), and the identified song was
    heard within HOLD. `previous` is the now playing as values('song_id', 'raw_data', ...)."""
    if _source(previous) != SOURCE:
        return False
    if reported_song_id not in (None, previous['raw_data'].get('replaced_song_id'), previous['song_id']):
        return False
    if previous['song_id'] is None:
        return True
    heard_at = _heard_at(previous)
    return heard_at is not None and now - heard_at <= HOLD


def identify(start: datetime, live: tuple[int, ...], item_seconds: float) -> Optional[Identified]:
    """The recording the window clearly is, or None. Several recordings of one upload (a song kept under
    two titles) are one: the most played title wins."""
    tail_start = max(0, len(live) - fingerprint_match.TAIL_ITEMS)
    found = fingerprint_index.candidates(live[tail_start:])
    recordings = SongRecording.objects.filter(id__in=[c.recording_id for c in found], fingerprint__isnull=False) \
        .select_related('song').in_bulk()
    placed = []
    for candidate in found:
        recording = recordings.get(candidate.recording_id)
        if recording is None or abs(recording.fingerprint_item_seconds - item_seconds) > audio_sync.ITEM_SECONDS_TOLERANCE:
            continue
        place = audio_sync.place_on(recording, start, live, item_seconds, near=candidate.offset - tail_start,
                                    search=CANDIDATE_SEARCH_ITEMS)
        if place is not None:
            placed.append(Identified(recording, place))
    if not placed:
        return None
    placed.sort(key=lambda identified: identified.place.ber)
    best = placed[0]

    def same_song(other: Identified) -> bool:
        return ((best.recording.youtube_video_id and other.recording.youtube_video_id == best.recording.youtube_video_id)
                or other.recording.song.name.casefold() == best.recording.song.name.casefold())

    rivals = [other for other in placed[1:] if not same_song(other)]
    if rivals and rivals[0].place.ber - best.place.ber < fingerprint_match.MIN_BER_MARGIN:
        return None
    return max((other for other in placed if same_song(other)),
               key=lambda other: (other.recording.priority, -other.recording.id))


def _lock(station_id: int) -> Optional[dict]:
    """Takes the lock every now playing writer takes (pod_metadata_service); the now playing."""
    Stations.objects.select_for_update(no_key=True).filter(id=station_id).values_list('id').first()
    return StationsNowPlaying.objects.filter(station_id=station_id).values(
        'song_id', 'listeners', 'timestamp', 'raw_data', 'recording_started_at').first()


def _replaced_song_id(previous: Optional[dict]) -> Optional[int]:
    if _source(previous) == SOURCE:
        return previous['raw_data'].get('replaced_song_id')
    return (previous or {}).get('song_id')


@transaction.atomic
def _show(station_id: int, identified: Identified, now: datetime) -> None:
    """The identified song becomes the station's now playing, as a song change."""
    previous = _lock(station_id)
    recording, place = identified.recording, identified.place
    song = recording.song
    started = place.audio_started_at or place.zero + timedelta(seconds=recording.fingerprint_sound_start_seconds or 0)
    stamp = stamp_history_row(station_id, started, now, song_changed=True)
    listeners = (previous or {}).get('listeners')
    StationsNowPlayingHistory.objects.create(
        station_id=station_id, song=song, listeners=listeners, timestamp=stamp.timestamp,
        song_started_at=stamp.song_started_at, timestamp_source=TIMESTAMP_SOURCE,
        recording_started_at=place.zero, recording_match_ber=place.ber, recording_measured_at=place.at,
        audio_started_at=place.audio_started_at,
    )
    now_playing, _ = StationsNowPlaying.objects.update_or_create(station_id=station_id, defaults={
        'timestamp': min(stamp.song_started_at, now), 'song': song, 'listeners': listeners,
        'thumbnail_url': song.thumbnail_url or None, 'error': None,
        'raw_data': {'source': SOURCE, 'recording_id': recording.id, 'heard_at': now.isoformat(),
                     'replaced_song_id': _replaced_song_id(previous)},
        'recording_started_at': place.zero, 'recording_rate': None,
    })
    Stations.objects.filter(id=station_id).exclude(latest_station_now_playing=now_playing) \
        .update(latest_station_now_playing=now_playing)


@transaction.atomic
def _forget(station_id: int, now: datetime) -> None:
    """The identified song is no longer heard and nothing else is: the station shows no song."""
    previous = _lock(station_id)
    if previous is None or previous['song_id'] is None:
        return
    stamp = stamp_history_row(station_id, now, now, song_changed=True)
    StationsNowPlayingHistory.objects.create(
        station_id=station_id, song=None, listeners=previous['listeners'], timestamp=stamp.timestamp,
        song_started_at=stamp.song_started_at, timestamp_source=TIMESTAMP_SOURCE)
    StationsNowPlaying.objects.filter(station_id=station_id).update(
        timestamp=min(stamp.song_started_at, now), song=None, thumbnail_url=None,
        recording_started_at=None, recording_rate=None,
        raw_data={'source': SOURCE, 'replaced_song_id': _replaced_song_id(previous)})


def _confirmed(station_id: int, now_playing: dict, start: datetime, live: tuple[int, ...],
               item_seconds: float, now: datetime) -> bool:
    """Whether the window is still the song the audio identified; if so, notes it heard and measures
    the rate the station plays it at."""
    if _source(now_playing) != SOURCE or not now_playing['song_id']:
        return False
    recording_id, zero = now_playing['raw_data'].get('recording_id'), now_playing['recording_started_at']
    if not recording_id or zero is None:
        return False
    recording = SongRecording.objects.filter(id=recording_id, fingerprint__isnull=False).first()
    if recording is None:
        return False
    expected = round(((start - zero).total_seconds() - recording.fingerprint_delay_seconds) / item_seconds)
    place = audio_sync.place_on(recording, start, live, item_seconds, near=expected,
                                search=round(CONFIRM_SEARCH.total_seconds() / item_seconds))
    if place is None:
        return False
    with transaction.atomic():
        current = _lock(station_id)
        if current is None or current['song_id'] != now_playing['song_id']:
            return True
        StationsNowPlaying.objects.filter(station_id=station_id).update(
            raw_data={**current['raw_data'], 'heard_at': now.isoformat()})
    row = (StationsNowPlayingHistory.objects
           .filter(station_id=station_id, song_id=now_playing['song_id'], song_started_at=now_playing['timestamp'])
           .order_by('-timestamp')
           .values('recording_started_at', 'recording_measured_at', 'recording_rate', 'audio_started_at',
                   'icy_delay_seconds').first())
    if row and row['recording_rate'] is None:
        play = audio_sync.Play(now_playing['song_id'], now_playing['timestamp'], row['recording_started_at'],
                               row['recording_measured_at'], None, row['audio_started_at'], row['icy_delay_seconds'])
        measurement = audio_sync.next_measurement(play, place)
        if measurement is not None:
            audio_sync.store(station_id, play, measurement, play.icy_delay_seconds)
    return True


def upsert(station_id: int, start: datetime, live: tuple[int, ...], item_seconds: float, now: datetime) -> dict:
    """Identifies the station's song from a pod's window where its metadata is missing or stale;
    `{"identify_in": seconds until the next window, "song_id": the song heard or None}`."""
    now_playing = StationsNowPlaying.objects.filter(station_id=station_id).values(
        'song_id', 'listeners', 'timestamp', 'raw_data', 'recording_started_at').first()
    if not needs_identification(now_playing, now):
        return {'identify_in': CHECK_SECONDS, 'song_id': None}
    if _confirmed(station_id, now_playing, start, live, item_seconds, now):
        return {'identify_in': IDENTIFY_SECONDS, 'song_id': now_playing['song_id']}
    identified = identify(start, live, item_seconds)
    if identified is not None:
        _show(station_id, identified, now)
        return {'identify_in': IDENTIFY_SECONDS, 'song_id': identified.recording.song_id}
    if _source(now_playing) == SOURCE and now_playing['song_id']:
        heard_at = _heard_at(now_playing)
        if heard_at is None or now - heard_at > HOLD:
            _forget(station_id, now)
    return {'identify_in': IDENTIFY_SECONDS, 'song_id': None}
