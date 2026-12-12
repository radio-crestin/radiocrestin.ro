"""Stations' uptime from the outage log (StationOutage), for the staff Overview and a partner's home.

Writing: radio_crestin_scraping's uptime service calls went_down / came_up when a station's reports flip (an ordinary
report, the state it already had, writes nothing here). A station reported down on its very first report opens one too.

Reading, over a window [start, end) of the dashboard, one query (the stations joined to their outages in it):
- A station is watched from when the log began (its table's migration: log_started) or when the station was made,
  whichever is later, until now; enabled stations only, and only those that ever reported (a station without an
  uptime row has no stream check).
- Its downtime is the part of its outages inside that; an outage still open runs until now.
- Uptime = 1 − downtime / watched time, over every station together (a station down 1 h of 100 station-hours: 99 %).
- Per bucket: the percent up (and the minutes down); a bucket nobody was watched in (before the log began, after
  now) is a gap, and the card says from when it is measured (measured_since) instead of drawing 100 % or 0 %.
- The period compared with is clipped to the same length as the current one so far (this week until now against
  last week until the same moment), and compared only once the log covers all of it (a few hours of it would read
  as 100 %).
Nothing older than LOG_KEPT is kept (forget_old, daily).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache

from django.db.migrations.recorder import MigrationRecorder
from django.db.models import FilteredRelation, Q
from django.utils import timezone

from superapp.apps.admin_portal.ui.dashboard import Rows
from superapp.apps.admin_portal.ui.dashboard.periods import next_bucket

from ..models import Stations, StationOutage
from . import overview_cache, station_health
from .all_clear import AllClear, no_outages

LOG_KEPT = timedelta(days=365)
LOG_MIGRATION = ('radio_crestin', '0096_station_outages')
KEPT_SECONDS = 60  # an open outage grows: the numbers are kept a minute
REASON_LENGTH = 200
LISTED = 5


# ---------------------------------------------------------------------------------------------------------------------
# Writing


def reason_of(raw_data) -> str:
    """The pod's words for why the stream is down, when its report has them."""
    reason = raw_data.get('reason') if isinstance(raw_data, dict) else ''
    return str(reason or '')[:REASON_LENGTH]


def went_down(station_id: int, at, reason: str = '') -> None:
    """Opens the station's outage (one INSERT; none if one is open already: one open outage a station)."""
    StationOutage.objects.bulk_create([StationOutage(station_id=station_id, started_at=at, reason=reason)],
                                      ignore_conflicts=True)
    overview_cache.bump(overview_cache.UPTIME)


def came_up(station_id: int, at) -> None:
    """Closes the station's open outage."""
    StationOutage.objects.filter(station_id=station_id, ended_at__isnull=True).update(ended_at=at)
    overview_cache.bump(overview_cache.UPTIME)


def forget_old(now: datetime | None = None) -> int:
    """Deletes the outages that ended more than LOG_KEPT ago; returns how many."""
    deleted, _ = StationOutage.objects.filter(ended_at__lt=(now or timezone.now()) - LOG_KEPT).delete()
    return deleted


# ---------------------------------------------------------------------------------------------------------------------
# Reading


@cache
def _log_started() -> datetime:
    app, name = LOG_MIGRATION
    found = MigrationRecorder.Migration.objects.filter(app=app, name=name).values_list('applied', flat=True).first()
    if found is None:
        raise LookupError(name)  # not kept: a process that asks before the migration ran asks again
    return found


def log_started() -> datetime | None:
    """When outages began to be recorded: when their table was made (its migration's time), read once per process
    once it is known."""
    try:
        return _log_started()
    except LookupError:
        return None


log_started.cache_clear = _log_started.cache_clear


@dataclass(frozen=True)
class Watched:
    pk: int
    title: str
    thumbnail_url: str
    since: datetime  # watched from


@dataclass(frozen=True)
class Outage:
    station_id: int
    started_at: datetime
    ended_at: datetime | None  # None: still down

    def overlap(self, start: datetime, end: datetime, now: datetime) -> float:
        """Its seconds down inside [start, end)."""
        later = max(self.started_at, start)
        earlier = min(self.ended_at or now, end, now)
        return max((earlier - later).total_seconds(), 0.0)


def _load(ids, start: datetime, end: datetime) -> tuple[list[Watched], list[Outage]]:
    """The watched stations (`ids`, or every one when None) and their outages that overlap [start, end), in one
    query: each station joined to those outages (a station without any comes once, with none)."""
    began = log_started()
    if began is None or (ids is not None and not ids):
        return [], []
    overlapping = Q(outages__started_at__lt=end) & (Q(outages__ended_at__isnull=True) | Q(outages__ended_at__gt=start))
    stations = Stations.objects.filter(disabled=False, latest_station_uptime__isnull=False)
    if ids is not None:
        stations = stations.filter(pk__in=ids)
    rows = (stations.annotate(down=FilteredRelation('outages', condition=overlapping))
            .values_list('pk', 'title', 'thumbnail_url', 'created_at', 'down__started_at', 'down__ended_at')
            .order_by('title', 'pk', 'down__started_at'))
    watched: dict[int, Watched] = {}
    outages = []
    for pk, title, thumbnail_url, created_at, started_at, ended_at in rows:
        watched.setdefault(pk, Watched(pk, title, thumbnail_url or '', max(began, created_at)))
        if started_at is not None:
            outages.append(Outage(pk, started_at, ended_at))
    return list(watched.values()), outages


def _ids(stations) -> tuple[int, ...] | None:
    return None if stations is None else tuple(sorted(stations))


def _watched_seconds(watched: list[Watched], start: datetime, end: datetime, now: datetime) -> float:
    return sum(max((min(end, now) - max(start, station.since)).total_seconds(), 0.0) for station in watched)


def _down_seconds(outages: list[Outage], watched: list[Watched], start, end, now) -> float:
    since = {station.pk: station.since for station in watched}
    return sum(outage.overlap(max(start, since[outage.station_id]), end, now)
               for outage in outages if outage.station_id in since)


def duration(seconds: float) -> str:
    """"45 min", "3 h", "2 days" (station_health.lasted)."""
    now = timezone.now()
    return station_health.lasted(now - timedelta(seconds=seconds), now)


def _percent(down: float, watched: float) -> float | None:
    return round(100 * (1 - down / watched), 2) if watched > 0 else None


@dataclass(frozen=True)
class Uptime:
    value: float | None  # percent up over the window (None: nobody watched in it)
    previous: float | None
    points: list  # [(bucket, percent up | None)]
    compare_points: list
    outages: int  # how many outages overlap the window
    measured_since: datetime | None = None  # when the log began, if inside the window: the buckets before are gaps

    @property
    def empty(self) -> bool:
        return self.value is None and self.previous is None


def _bucket_percent(buckets, interval, outages, watched, limit_start, limit_end, now) -> list[tuple]:
    """Each bucket's percent up; None for a bucket nobody was watched in."""
    points = []
    for bucket in buckets:
        start, end = max(bucket, limit_start), min(next_bucket(bucket, interval), limit_end)
        seconds = _watched_seconds(watched, start, end, now)
        points.append((bucket, _percent(_down_seconds(outages, watched, start, end, now), seconds)))
    return points


def uptime(station_ids, window, now: datetime | None = None) -> Uptime:
    """Uptime over the dashboard's window, the minutes down per bucket, and the same for the period compared with;
    of the stations `station_ids` (None: every watched station). One query, kept a minute."""
    now = now or timezone.now()
    key = f'uptime:{_ids(station_ids)}:{window.key()}'
    return overview_cache.kept(key, KEPT_SECONDS, lambda: _uptime(station_ids, window, now), overview_cache.UPTIME)


def _uptime(station_ids, window, now) -> Uptime:
    first = window.compare_start if window.compared else window.start
    watched, outages = _load(station_ids, min(first, window.start), window.end)
    current = [outage for outage in outages if outage.overlap(window.start, window.end, now) > 0]
    value = _percent(_down_seconds(outages, watched, window.start, window.end, now),
                     _watched_seconds(watched, window.start, window.end, now))
    points = _bucket_percent(window.buckets(), window.interval, outages, watched, window.start, window.end, now)
    began = log_started()
    since = _measured_since(window)
    if not window.compared or began is None or began > window.compare_start:
        return Uptime(value, None, points, [], len(current), since)
    then = window.compare_start + (now - window.start)  # the same moment of the period compared with
    previous = _percent(_down_seconds(outages, watched, window.compare_start, window.compare_end, then),
                        _watched_seconds(watched, window.compare_start, window.compare_end, then))
    earlier = _bucket_percent(window.compare_buckets(), window.interval, outages, watched, window.compare_start,
                              window.compare_end, then)
    compare_points = [(bucket, percent) for (bucket, _now), (_then, percent) in zip(points, earlier, strict=False)]
    if not any(percent is not None for _bucket, percent in compare_points):
        return Uptime(value, None, points, [], len(current), since)
    return Uptime(value, previous, points, compare_points, len(current), since)


@dataclass(frozen=True)
class StationUptime:
    pk: int
    title: str
    thumbnail_url: str
    percent: float | None
    down_seconds: float
    outages: int
    down_now: bool

    @property
    def down_for(self) -> str:
        return duration(self.down_seconds)


def per_station(station_ids, start: datetime, end: datetime, now: datetime | None = None) -> list[StationUptime]:
    """Each watched station's uptime in [start, end) (`station_ids`, None: every one), the most down first (one
    query)."""
    now = now or timezone.now()
    watched, outages = _load(station_ids, start, end)
    rows = []
    for station in watched:
        own = [outage for outage in outages if outage.station_id == station.pk]
        down = _down_seconds(own, [station], start, end, now)
        rows.append(StationUptime(
            station.pk, station.title, station.thumbnail_url,
            _percent(down, _watched_seconds([station], start, end, now)), down,
            sum(1 for outage in own if outage.overlap(start, end, now) > 0),
            any(outage.ended_at is None for outage in own)))
    return sorted(rows, key=lambda row: (-row.down_seconds, row.title))


def _measured_since(window) -> datetime | None:
    began = log_started()
    return began if began is not None and began > window.start else None


def most_down(station_ids, window, now: datetime | None = None, shown: int = LISTED) -> Rows | AllClear:
    """The stations down longest in the window (those down at all); none down: that they all stayed on air. Kept a
    minute."""
    now = now or timezone.now()

    def compute():
        stations = per_station(station_ids, window.start, window.end, now)
        down = [row for row in stations if row.down_seconds > 0]
        if stations and not down:
            return no_outages(len(stations), _measured_since(window))
        return Rows(down[:shown], len(down))

    key = f'uptime:most:{_ids(station_ids)}:{window.key()}'
    return overview_cache.kept(key, KEPT_SECONDS, compute, overview_cache.UPTIME)


@dataclass(frozen=True)
class OutageRow:
    station: str
    started_at: datetime
    ended_at: datetime | None
    seconds: float

    @property
    def lasted(self) -> str:
        return duration(self.seconds)


def latest_outages(station_ids, window, now: datetime | None = None, shown: int = LISTED) -> Rows | AllClear:
    """The latest outages that overlap the window, the newest first: station, when, how long; none: that the stations
    stayed on air (one query)."""
    now = now or timezone.now()
    watched, outages = _load(station_ids, window.start, window.end)
    if watched and not outages:
        return no_outages(len(watched), _measured_since(window))
    titles = {station.pk: station.title for station in watched}
    outages.sort(key=lambda outage: outage.started_at, reverse=True)
    rows = [OutageRow(titles[outage.station_id], outage.started_at, outage.ended_at,
                      ((outage.ended_at or now) - outage.started_at).total_seconds())
            for outage in outages[:shown]]
    return Rows(rows, len(outages))


__all__ = [
    'LOG_KEPT', 'came_up', 'forget_old', 'latest_outages', 'log_started', 'most_down', 'per_station', 'reason_of',
    'uptime', 'went_down',
]
