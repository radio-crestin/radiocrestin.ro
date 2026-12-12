"""When a song's recording started on a station, measured from the station's own audio.

A streaming pod fingerprints the HLS segments it publishes (`streaming/live_streaming/scripts/
audio_signature.py`) and, every 20 s after a song's title changes, sends a window of the station's
audio from 25 s before the title (the newest 500 items at most), dated by the segments'
PROGRAM-DATE-TIME: the clock the apps play by. This places the window in the fingerprint of the
song's recording (stored by the lyrics worker, `SongRecording`; fingerprint_match.placed) and
stores when the recording's 0:00 played (`recording_started_at`) on the song's history rows and,
while it plays, on the station's now playing. The apps time synced lyrics from it: a station's
title is often seconds off its audio (10-16 s early on some, measured), and a station may cut the
intro. The window reaches back before the title, so it also shows when the song started to be
heard (`audio_started_at`): what the title's time should have been. With when the pod read the
song's ICY title (`title_read_at`), that is the station's ICY delay for the song
(`icy_delay_seconds`), from which station_metadata_delay sets the station's delay offset.

Later windows keep checking the place. One at least RATE_SPAN after the first measures the speed
the station plays our copy at (`recording_rate`, seconds of the recording per second of the
station: a re-upload of "Păstorul meu" ran 0.8% slower) and corrects 0:00 with it; until then the
apps take the rate as 1. One that places 0:00 elsewhere means the station plays another edit than
our copy (a bar left out, an intro cut): 0:00 moves to it, so the lyrics follow what is played,
and the rate is measured again from there.

The pod stops sending for the current song once this answers `want: false`: the song is measured
with its rate, or it has no recording to measure it against.
"""
import struct
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from django.db import transaction
from django.db.models.functions import Coalesce
from django.utils import timezone

from ..models import SongRecording, Stations, StationsNowPlaying, StationsNowPlayingHistory
from . import fingerprint_match, station_metadata_delay
from .history_timeline import stamp_history_row

# Song plays whose start is this long before a window may still overlap it (a long song). The
# windows reach back 25 s before a title, and up to 500 items (62 s).
PLAY_LOOKBACK = timedelta(minutes=15)
# The recording's 0:00 may be this far from the metadata's song start: late or early titles,
# a station that skips the intro.
MAX_SHIFT = timedelta(minutes=3)
# The pods' and the recordings' fingerprints must come from the same Chromaprint setup.
ITEM_SECONDS_TOLERANCE = 0.01
# `timestamp_source` of the history row a measurement adds.
TIMESTAMP_SOURCE = 'audio_match'
# The rate is measured between windows this far apart: a match is exact to one fingerprint item
# (0.124 s), so the rate to about 0.1%.
RATE_SPAN = timedelta(seconds=100)
# A rate further from 1 than this is a bad match, not a copy at another speed.
MAX_RATE_DEVIATION = 0.03


@dataclass(frozen=True)
class Play:
    song_id: int
    started_at: datetime
    recording_started_at: Optional[datetime] = None
    recording_measured_at: Optional[datetime] = None
    recording_rate: Optional[float] = None
    audio_started_at: Optional[datetime] = None
    icy_delay_seconds: Optional[float] = None

    @property
    def measured(self) -> bool:
        """Its 0:00 and rate are known (or 0:00 alone, measured before rates were)."""
        return self.recording_rate is not None or bool(self.recording_started_at and not self.recording_measured_at)


@dataclass(frozen=True)
class Measurement:
    zero: datetime                  # when 0:00 played
    ber: float
    measured_at: datetime           # where the window that found 0:00 was placed from (its newest 20 s)
    rate: Optional[float] = None
    audio_started_at: Optional[datetime] = None


@dataclass(frozen=True)
class Place:
    """Where one window put the recording: 0:00 at rate 1, from the window's newest 20 s at `at`."""
    zero: datetime
    at: datetime
    ber: float
    audio_started_at: Optional[datetime]


def items_of(data: bytes) -> tuple[int, ...]:
    return struct.unpack(f'<{len(data) // 4}I', data[:len(data) // 4 * 4])


def _plays(station_id: int, start: datetime, end: datetime) -> list[Play]:
    """The station's song plays that overlap [start, end], newest first."""
    rows = (StationsNowPlayingHistory.objects
            .filter(station_id=station_id, timestamp__lte=end, timestamp__gte=start - PLAY_LOOKBACK)
            .annotate(started=Coalesce('song_started_at', 'timestamp'))
            .order_by('-timestamp').values_list('song_id', 'started', 'recording_started_at',
                                                'recording_measured_at', 'recording_rate', 'audio_started_at',
                                                'icy_delay_seconds')[:50])
    plays, seen = [], set()
    for song_id, started, *recording in rows:
        if started in seen:
            continue
        seen.add(started)
        plays.append(Play(song_id, started, *recording))
        if started <= start:
            break
    return [play for play in plays if play.song_id]


def place_on(recording: SongRecording, start: datetime, live: tuple[int, ...], item_seconds: float,
             near: Optional[int] = None, search: Optional[int] = None) -> Optional[Place]:
    """Where the window is in the recording (fingerprint_match.placed; `near` and `search` limit where
    its item 0 may be), or None."""
    placement = fingerprint_match.placed(items_of(bytes(recording.fingerprint)), live, near=near, search=search)
    if placement is None:
        return None
    zero = start - timedelta(seconds=recording.fingerprint_delay_seconds + placement.offset * item_seconds)
    heard = None
    if placement.first > 0:         # the window reaches back to before the song
        heard = (zero + timedelta(seconds=recording.fingerprint_sound_start_seconds or 0) if placement.from_start
                 else start + timedelta(seconds=placement.first * item_seconds))
    tail_start = max(0, len(live) - fingerprint_match.TAIL_ITEMS)
    return Place(zero, start + timedelta(seconds=tail_start * item_seconds), placement.ber, heard)


def _place(play: Play, recording: SongRecording, start: datetime, live: tuple[int, ...],
           item_seconds: float) -> Optional[Place]:
    """Where the window is in the play's recording, with 0:00 near the metadata's song start, or None."""
    elapsed_items = round((start - play.started_at).total_seconds() / item_seconds)
    place = place_on(recording, start, live, item_seconds, near=elapsed_items,
                     search=round(MAX_SHIFT.total_seconds() / item_seconds))
    return place if place is not None and abs(place.zero - play.started_at) <= MAX_SHIFT else None


def next_measurement(play: Play, place: Place) -> Optional[Measurement]:
    """What this window changes: the first 0:00; the rate, from one at least RATE_SPAN after it
    that agrees; or a new 0:00 where the station's audio no longer follows ours. None: nothing."""
    heard = play.audio_started_at or place.audio_started_at
    if play.recording_measured_at is None:
        return Measurement(place.zero, place.ber, place.at, audio_started_at=heard)
    first_at, first_zero = play.recording_measured_at, play.recording_started_at
    span = (place.at - first_at).total_seconds()
    if span <= 0:
        return None
    # Seconds into the recording at each window (0:00 taken at rate 1, as each measured it).
    first_position = (first_at - first_zero).total_seconds()
    position = (place.at - place.zero).total_seconds()
    rate = (position - first_position) / span
    if abs(rate - 1) > MAX_RATE_DEVIATION:
        # Another edit than our copy, from somewhere between the two windows: 0:00 follows this one.
        return Measurement(place.zero, place.ber, place.at, audio_started_at=heard)
    if span < RATE_SPAN.total_seconds():
        return None
    corrected = first_at - timedelta(seconds=first_position / rate)
    return Measurement(corrected, place.ber, first_at, round(rate, 5), audio_started_at=heard)


def _icy_delay(play: Play, measurement: Measurement, title_read_at: Optional[datetime]) -> Optional[float]:
    """Seconds from the song's start in the audio to when the pod read its ICY title (positive: the
    title came late), once the song's start is known; the play's, when it has one already."""
    if play.icy_delay_seconds is not None or title_read_at is None or measurement.audio_started_at is None:
        return play.icy_delay_seconds
    if abs(title_read_at - play.started_at) > MAX_SHIFT:
        return None             # the pod's title is another song than this play
    return round((title_read_at - measurement.audio_started_at).total_seconds(), 2)


@transaction.atomic
def store(station_id: int, play: Play, measurement: Measurement, icy_delay: Optional[float] = None) -> None:
    """Writes the measurement on the play's history rows and, while it plays, on the station's now
    playing plus one more history row: like a listener-count change, it makes the station part of
    the apps' next `changes_from_timestamp` diff, which only sees new rows."""
    # The lock the pods' reports take (services/pod_metadata_service.py): rows stay in order.
    Stations.objects.select_for_update(no_key=True).filter(id=station_id).values_list('id').first()
    rows = StationsNowPlayingHistory.objects.filter(station_id=station_id, song_id=play.song_id)
    fields = {'recording_started_at': measurement.zero, 'recording_match_ber': measurement.ber,
              'recording_measured_at': measurement.measured_at, 'recording_rate': measurement.rate,
              'audio_started_at': measurement.audio_started_at, 'icy_delay_seconds': icy_delay}
    (rows.filter(song_started_at=play.started_at) | rows.filter(song_started_at__isnull=True, timestamp=play.started_at)
     ).update(**fields)
    now_playing = StationsNowPlaying.objects.filter(
        station_id=station_id, song_id=play.song_id, timestamp=play.started_at).first()
    if now_playing is None:
        return
    now_playing.recording_started_at, now_playing.recording_rate = measurement.zero, measurement.rate
    now_playing.save(update_fields=['recording_started_at', 'recording_rate', 'updated_at'])
    now = timezone.now()
    stamp = stamp_history_row(station_id, now, now, song_changed=False)
    StationsNowPlayingHistory.objects.create(
        station_id=station_id, song_id=play.song_id, listeners=now_playing.listeners,
        timestamp=stamp.timestamp, song_started_at=stamp.song_started_at or play.started_at,
        timestamp_source=TIMESTAMP_SOURCE, **fields,
    )


def upsert(station_id: int, start: datetime, live: tuple[int, ...], item_seconds: float,
           title_read_at: Optional[datetime] = None) -> dict:
    """Measures the plays the window overlaps; `{"want": bool, "matched": [song ids]}`, want being
    whether the station's current play still needs windows. `title_read_at`: when the pod read the
    current song's ICY title."""
    end = start + timedelta(seconds=len(live) * item_seconds)
    plays = _plays(station_id, start, end)
    recordings = {r.song_id: r for r in SongRecording.objects.filter(
        song_id__in=[play.song_id for play in plays], fingerprint__isnull=False,
    ).only('song_id', 'fingerprint', 'fingerprint_item_seconds', 'fingerprint_delay_seconds',
           'fingerprint_sound_start_seconds')}
    matched, want = [], False
    for index, play in enumerate(plays):
        recording = recordings.get(play.song_id)
        usable = (recording is not None
                  and abs(recording.fingerprint_item_seconds - item_seconds) <= ITEM_SECONDS_TOLERANCE)
        if play.measured or not usable:
            continue
        # The playing song's windows keep coming until its rate is measured too.
        want = want or index == 0
        place = _place(play, recording, start, live, item_seconds)
        measurement = place and next_measurement(play, place)
        if measurement is None:
            continue
        if measurement.rate is not None:
            want = want and index != 0
        icy_delay = _icy_delay(play, measurement, title_read_at if index == 0 else None)
        store(station_id, play, measurement, icy_delay)
        matched.append(play.song_id)
        if icy_delay is not None and play.icy_delay_seconds is None:
            station_metadata_delay.upsert(station_id)
    return {'want': want, 'matched': matched}
