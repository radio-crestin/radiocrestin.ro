"""Each station's audience and plays per day (StationListeningDay) and per song and day (StationSongDay), rolled up
from the now-playing history, which keeps only NOW_PLAYING_HISTORY_RETENTION_DAYS (7): the partner portal shows a
month from these (partners/services/stats.py).

How the history becomes numbers. A history row is written when a station's song or listener count changes, so a row
stands until the station's next row: its listener count is the audience for that time, its song is what played.
A row stands at most LONGEST_REPORT: a longer silence (the scraper or the station stopped reporting) is a gap, not
an audience. Per day (Bucharest calendar days, hours of the day in Bucharest):

- listener_seconds: listeners × the seconds each count stood; reported_seconds: the seconds a count stood. Their
  ratio is the average audience while the station reported one; listener_seconds / 3600 the listening hours.
- peak_listeners: the highest count that stood that day.
- plays: the song starts that day, known song or not (a listener-count row repeats its song's start: counted
  once). The history from before the catalogue's rebuild (9 Dec 2026) lost its songs, and a title we couldn't name
  is still a song played; songs: the different known songs among them, and only known songs get song days. A song
  that started before midnight counts on the day it started; its audience counts on the day it was heard.

A day is filled once it is over and the history still holds all of it (from LONGEST_REPORT before its midnight, so
the report standing at midnight is known); the task (tasks/update_listening_days.py) runs hourly, fills every such
day not filled yet (the first run fills what the history holds: the backfill) and drops song days older than
SONG_DAYS_KEPT. Filling a day again gives the same rows.

Radio Creștin's own listeners (HLS). The counts above are the stations' servers'; people who listen through our own
HLS streams are counted apart, never added into them:

- Recorded: each minute, tasks/record_hls_listeners.py counts the HLS sessions active in the last minute
  (ListeningSessions, as the apps' "listeners" do), one aggregate query, and writes them in one insert
  (HlsListenerMinute): a row per station with listeners and the minute's total (station empty), the total also when
  it is 0, so a minute without it was not recorded. ListeningSessions keeps only live sessions; these rows are the
  only history of them. About 40 rows a minute at most; kept as long as the now-playing history (the hourly task
  drops older ones, services/hls_listeners.py forget_old).
- Rolled up here, per station and day, beside the servers' numbers: hls_listener_seconds (listeners × 60 for each
  minute), hls_recorded_seconds (60 for each minute recorded: the same for every station; 0 is a day not recorded,
  a gap, never 0 listeners), hls_peak_listeners, and the same by hour. total_peak_listeners is the most listeners at
  once of both together: at each recorded minute, the station's HLS listeners plus the count its server reported
  then (or the server's own peak, if higher). On a recorded day every enabled station gets a row, also with no
  listener at all (0, not a gap).
- Read: a station's HLS average is hls_listener_seconds / hls_recorded_seconds; with its servers' average (their
  ratio above) it makes the station's total; stations add up. Listening hours add both listener seconds. The admin's
  Overview reads the minutes for its 7 days (services/overview.py), the station owners' statistics these days
  (partners/services/stats.py); both show the two apart, „Serverele stațiilor” and „Radio Creștin (HLS)”, and their
  total. Days and hours before the recording began are gaps for HLS.
"""

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from ..models import StationListeningDay, Stations, StationSongDay, StationsNowPlayingHistory
from . import hls_listeners, overview_cache

DAY_TIME_ZONE = ZoneInfo('Europe/Bucharest')
LONGEST_REPORT = timedelta(minutes=30)
SONG_DAYS_KEPT = 35
HOURS = 24
HOUR = timedelta(hours=1)


def day_start(day: date) -> datetime:
    return datetime.combine(day, time(), DAY_TIME_ZONE)


def day_end(day: date) -> datetime:
    """The next midnight (a day is 23 or 25 hours long when the clocks change)."""
    return day_start(day + timedelta(days=1))


def local_day(moment: datetime) -> date:
    return moment.astimezone(DAY_TIME_ZONE).date()


@dataclass
class _Audience:
    listener_seconds: float = 0.0
    reported_seconds: float = 0.0

    def add(self, listeners: int, seconds: float):
        self.listener_seconds += listeners * seconds
        self.reported_seconds += seconds


@dataclass
class _SongTally:
    audience: _Audience = field(default_factory=_Audience)
    starts: set = field(default_factory=set)


@dataclass
class _StationTally:
    audience: _Audience = field(default_factory=_Audience)
    peak: int | None = None
    by_hour: list[_Audience] = field(default_factory=lambda: [_Audience() for _hour in range(HOURS)])
    songs: dict[int, _SongTally] = field(default_factory=lambda: defaultdict(_SongTally))
    starts: set = field(default_factory=set)
    stretches: list[tuple[datetime, datetime, int]] = field(default_factory=list)  # the counts, in time order
    hls_seconds: float = 0.0
    hls_peak: int | None = None
    hls_by_hour: list[float] = field(default_factory=lambda: [0.0] * HOURS)
    total_peak: int | None = None

    def heard(self, listeners: int, song_id: int | None, start: datetime, end: datetime):
        """`listeners` stood from `start` to `end` (inside the day), while `song_id` played."""
        seconds = (end - start).total_seconds()
        self.stretches.append((start, end, listeners))
        self.audience.add(listeners, seconds)
        self.peak = listeners if self.peak is None else max(self.peak, listeners)
        if song_id is not None:
            self.songs[song_id].audience.add(listeners, seconds)
        for piece_start, piece_end in _hours(start, end):
            hour = piece_start.astimezone(DAY_TIME_ZONE).hour
            self.by_hour[hour].add(listeners, (piece_end - piece_start).total_seconds())

    def played(self, song_id: int | None, started: datetime):
        self.starts.add(started)
        if song_id is not None:
            self.songs[song_id].starts.add(started)

    @property
    def plays(self) -> int:
        return len(self.starts)

    def reported_at(self, moment: datetime) -> int:
        """The count the station's server reported standing at `moment` (0: none)."""
        index = bisect_right(self.stretches, moment, key=lambda stretch: stretch[0]) - 1
        if index >= 0 and moment < self.stretches[index][1]:
            return self.stretches[index][2]
        return 0

    def streamed(self, listeners: int, minute: datetime):
        """`listeners` listened through our HLS streams during `minute`."""
        seconds = listeners * hls_listeners.SAMPLE_SECONDS
        self.hls_seconds += seconds
        self.hls_by_hour[minute.astimezone(DAY_TIME_ZONE).hour] += seconds
        self.hls_peak = listeners if self.hls_peak is None else max(self.hls_peak, listeners)
        together = listeners + self.reported_at(minute)
        self.total_peak = together if self.total_peak is None else max(self.total_peak, together)

    @property
    def peak_together(self) -> int | None:
        """The most listeners at once, servers' and HLS together."""
        known = [peak for peak in (self.peak, self.total_peak) if peak is not None]
        return max(known) if known else None


def _hours(start: datetime, end: datetime):
    """[start, end) cut at the hours (Bucharest's offset is whole hours: its hours start with UTC's)."""
    while start < end:
        boundary = start.replace(minute=0, second=0, microsecond=0) + HOUR
        piece_end = min(boundary, end)
        yield start, piece_end
        start = piece_end


def _tally(day: date, now: datetime) -> dict[int, _StationTally]:
    """Every station's numbers for `day`, from its history rows (one query, read in chunks)."""
    start, end = day_start(day), day_end(day)
    rows = (
        StationsNowPlayingHistory.objects
        .filter(timestamp__gte=start - LONGEST_REPORT, timestamp__lt=end + LONGEST_REPORT)
        .order_by('station_id', 'timestamp', 'id')
        .values_list('station_id', 'timestamp', 'song_started_at', 'song_id', 'listeners')
    )
    tallies: dict[int, _StationTally] = defaultdict(_StationTally)
    previous = None
    for row in rows.iterator(chunk_size=5000):
        if previous is not None:
            _count(tallies, previous, row[1] if row[0] == previous[0] else None, start, end, now)
        previous = row
    if previous is not None:
        _count(tallies, previous, None, start, end, now)
    return tallies


def _count(tallies, row, next_timestamp, start, end, now):
    """One history row: its song start if it is a play of the day, and the audience while it stood, inside the day."""
    station_id, timestamp, song_started_at, song_id, listeners = row
    song_start = song_started_at or timestamp
    if start <= song_start < end:
        tallies[station_id].played(song_id, song_start)
    stood_until = timestamp + LONGEST_REPORT
    if next_timestamp is not None:
        stood_until = min(stood_until, next_timestamp)
    heard_from, heard_until = max(timestamp, start), min(stood_until, end, now)
    if listeners is not None and heard_from < heard_until:
        tallies[station_id].heard(listeners, song_id, heard_from, heard_until)


def _streamed(day: date, tallies: dict[int, _StationTally]) -> list[int]:
    """Adds `day`'s HLS listeners to the tallies (a tally for every enabled station when the day was recorded);
    returns the seconds recorded at each hour of the day (all 0: not recorded)."""
    recorded = [0] * HOURS
    for minute, station_id, listeners in hls_listeners.minutes_of_day(day_start(day), day_end(day)):
        if station_id is None:
            recorded[minute.astimezone(DAY_TIME_ZONE).hour] += hls_listeners.SAMPLE_SECONDS
        elif listeners:
            tallies[station_id].streamed(listeners, minute)
    if any(recorded):
        for station_id in Stations.objects.filter(disabled=False).values_list('pk', flat=True):
            tallies[station_id]  # noqa: B018 (a recorded day with nobody listening is 0, not a gap)
    return recorded


def _known(peak: int | None, recorded: bool) -> int | None:
    """A peak, 0 on a recorded day nobody listened through HLS (None: unknown)."""
    if peak is None and recorded:
        return 0
    return peak


def fill_day(day: date, now: datetime | None = None) -> int:
    """Writes `day`'s rows from the history and the HLS minutes, replacing the ones it had (one transaction).
    Returns the stations."""
    now = now or timezone.now()
    tallies = _tally(day, now)
    recorded = _streamed(day, tallies)
    station_days, song_days = [], []
    for station_id, tally in tallies.items():
        played = {song_id: song for song_id, song in tally.songs.items() if song.starts}
        station_days.append(StationListeningDay(
            station_id=station_id, day=day,
            listener_seconds=round(tally.audience.listener_seconds),
            reported_seconds=round(tally.audience.reported_seconds),
            peak_listeners=tally.peak, plays=tally.plays, songs=len(played),
            listener_seconds_by_hour=[round(hour.listener_seconds) for hour in tally.by_hour],
            reported_seconds_by_hour=[round(hour.reported_seconds) for hour in tally.by_hour],
            hls_listener_seconds=round(tally.hls_seconds), hls_recorded_seconds=sum(recorded),
            hls_peak_listeners=_known(tally.hls_peak, any(recorded)),
            total_peak_listeners=_known(tally.peak_together, any(recorded)),
            hls_listener_seconds_by_hour=[round(seconds) for seconds in tally.hls_by_hour],
            hls_recorded_seconds_by_hour=recorded,
        ))
        song_days += [
            StationSongDay(
                station_id=station_id, song_id=song_id, day=day, plays=len(song.starts),
                listener_seconds=round(song.audience.listener_seconds),
                reported_seconds=round(song.audience.reported_seconds),
            )
            for song_id, song in tally.songs.items()
        ]
    with transaction.atomic():
        StationListeningDay.objects.filter(day=day).delete()
        StationSongDay.objects.filter(day=day).delete()
        StationListeningDay.objects.bulk_create(station_days, batch_size=1000)
        StationSongDay.objects.bulk_create(song_days, batch_size=2000)
    return len(station_days)


def fillable_days(now: datetime | None = None) -> list[date]:
    """The days that are over and that the history holds whole (from LONGEST_REPORT before their midnight to
    LONGEST_REPORT after the next), oldest first."""
    now = now or timezone.now()
    earliest = StationsNowPlayingHistory.objects.order_by('timestamp').values_list('timestamp', flat=True).first()
    if earliest is None:
        return []
    first = local_day(earliest + LONGEST_REPORT)
    if day_start(first) < earliest + LONGEST_REPORT:
        first += timedelta(days=1)
    last = local_day(now - LONGEST_REPORT) - timedelta(days=1)
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


def fill(now: datetime | None = None, again: bool = False) -> list[date]:
    """Fills the fillable days not filled yet (every one with `again`), drops the song days older than
    SONG_DAYS_KEPT and the HLS minutes older than the history, and moves the portal's cache version when anything
    changed. Returns the days filled."""
    now = now or timezone.now()
    days = fillable_days(now)
    if days and not again:
        done = set(StationListeningDay.objects.filter(day__gte=days[0]).values_list('day', flat=True).distinct())
        days = [day for day in days if day not in done]
    for day in days:
        fill_day(day, now)
    dropped, _kinds = StationSongDay.objects.filter(day__lt=local_day(now) - timedelta(days=SONG_DAYS_KEPT)).delete()
    hls_listeners.forget_old(now)
    if days or dropped:
        overview_cache.bump(overview_cache.LISTENING)
    return days
