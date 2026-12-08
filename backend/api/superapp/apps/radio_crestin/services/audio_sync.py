"""When a song's recording started on a station, measured from the station's own audio.

A streaming pod fingerprints the HLS segments it publishes (`streaming/live_streaming/scripts/
audio_signature.py`) and, after each song change, sends ~20 s windows dated by the segments'
PROGRAM-DATE-TIME: the clock the apps play by. This finds the window inside the fingerprint of the
song's recording (stored by the lyrics worker, `SongRecording`) and stores when the recording's 0:00
played (`recording_started_at`) on the song's history rows and, while it plays, on the station's
now playing. The apps time synced lyrics from it: the metadata's song start is often seconds off,
and a station may cut the intro.

Our copy of a recording may play at another speed than the station's (a re-upload of "Păstorul
meu" ran 0.8% slower): a second window at least RATE_SPAN after the first measures the rate
(`recording_rate`, seconds of the recording per second of the station) and corrects 0:00 with it.
Until then the apps take the rate as 1.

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
from . import fingerprint_match
from .history_timeline import stamp_history_row

# Song plays whose start is this long before a window may still overlap it (a long song).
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

    @property
    def measured(self) -> bool:
        """Its 0:00 and rate are known (or 0:00 alone, measured before rates were)."""
        return self.recording_rate is not None or bool(self.recording_started_at and not self.recording_measured_at)


@dataclass(frozen=True)
class Measurement:
    zero: datetime                  # when 0:00 played
    ber: float
    measured_at: datetime           # the start of the first window found
    rate: Optional[float] = None


def items_of(data: bytes) -> tuple[int, ...]:
    return struct.unpack(f'<{len(data) // 4}I', data[:len(data) // 4 * 4])


def _plays(station_id: int, start: datetime, end: datetime) -> list[Play]:
    """The station's song plays that overlap [start, end], newest first."""
    rows = (StationsNowPlayingHistory.objects
            .filter(station_id=station_id, timestamp__lte=end, timestamp__gte=start - PLAY_LOOKBACK)
            .annotate(started=Coalesce('song_started_at', 'timestamp'))
            .order_by('-timestamp').values_list('song_id', 'started', 'recording_started_at',
                                                'recording_measured_at', 'recording_rate')[:50])
    plays, seen = [], set()
    for song_id, started, *recording in rows:
        if started in seen:
            continue
        seen.add(started)
        plays.append(Play(song_id, started, *recording))
        if started <= start:
            break
    return [play for play in plays if play.song_id]


def _measure(play: Play, recording: SongRecording, start: datetime, live: tuple[int, ...],
             item_seconds: float) -> Optional[tuple[datetime, float]]:
    """When the recording's 0:00 played and the match's bit error rate, or None."""
    reference = items_of(bytes(recording.fingerprint))
    elapsed_items = round((start - play.started_at).total_seconds() / item_seconds)
    match = fingerprint_match.find(reference, live, near=elapsed_items,
                                   search=round(MAX_SHIFT.total_seconds() / item_seconds))
    if match is None:
        return None
    zero = start - timedelta(seconds=recording.fingerprint_delay_seconds + match.offset * item_seconds)
    if abs(zero - play.started_at) > MAX_SHIFT:
        return None
    return zero, match.ber


def _with_rate(play: Play, start: datetime, zero: datetime, ber: float) -> Optional[Measurement]:
    """The play's first measurement and this one, `RATE_SPAN` or more later, as 0:00 and a rate;
    None when they disagree too much to be the same recording."""
    first_at, first_zero = play.recording_measured_at, play.recording_started_at
    # Seconds into the recording at each window's start (0:00 taken at rate 1, as measured).
    first_position = (first_at - first_zero).total_seconds()
    position = (start - zero).total_seconds()
    rate = (position - first_position) / (start - first_at).total_seconds()
    if abs(rate - 1) > MAX_RATE_DEVIATION:
        return None
    corrected = first_at - timedelta(seconds=first_position / rate)
    return Measurement(corrected, ber, first_at, round(rate, 5))


@transaction.atomic
def _store(station_id: int, play: Play, measurement: Measurement) -> None:
    """Writes the measurement on the play's history rows and, while it plays, on the station's now
    playing plus one more history row: like a listener-count change, it makes the station part of
    the apps' next `changes_from_timestamp` diff, which only sees new rows."""
    # The lock the pods' reports take (services/pod_metadata_service.py): rows stay in order.
    Stations.objects.select_for_update(no_key=True).filter(id=station_id).values_list('id').first()
    rows = StationsNowPlayingHistory.objects.filter(station_id=station_id, song_id=play.song_id)
    fields = {'recording_started_at': measurement.zero, 'recording_match_ber': measurement.ber,
              'recording_measured_at': measurement.measured_at, 'recording_rate': measurement.rate}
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


def upsert(station_id: int, start: datetime, live: tuple[int, ...], item_seconds: float) -> dict:
    """Measures the plays the window overlaps; `{"want": bool, "matched": [song ids]}`, want being
    whether the station's current play still needs windows."""
    end = start + timedelta(seconds=len(live) * item_seconds)
    plays = _plays(station_id, start, end)
    recordings = {r.song_id: r for r in SongRecording.objects.filter(
        song_id__in=[play.song_id for play in plays], fingerprint__isnull=False,
    ).only('song_id', 'fingerprint', 'fingerprint_item_seconds', 'fingerprint_delay_seconds')}
    matched, want = [], False
    for index, play in enumerate(plays):
        recording = recordings.get(play.song_id)
        usable = (recording is not None
                  and abs(recording.fingerprint_item_seconds - item_seconds) <= ITEM_SECONDS_TOLERANCE)
        if play.measured or not usable:
            continue
        # The playing song's windows keep coming until its rate is measured too.
        want = want or index == 0
        if play.recording_measured_at and start - play.recording_measured_at < RATE_SPAN:
            continue
        measured = _measure(play, recording, start, live, item_seconds)
        if measured is None:
            continue
        zero, ber = measured
        if play.recording_measured_at is None:
            measurement = Measurement(zero, ber, start)
        else:
            measurement = _with_rate(play, start, zero, ber)
            if measurement is None:
                continue
            want = want and index != 0
        _store(station_id, play, measurement)
        matched.append(play.song_id)
    return {'want': want, 'matched': matched}
