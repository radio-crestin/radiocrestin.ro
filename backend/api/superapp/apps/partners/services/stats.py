"""A station owner's numbers in the admin: its home dashboard (partners/dashboard_widgets.py) and "Songs"
(admin/partner_songs.py), for its own stations only. Aggregates only: nothing about one listener (device, IP, email,
browser) is read or shown.

Where they come from:
- Now: each station's own count (its latest report, if from the last hour) plus the listeners of Radio Creștin's
  stream (sessions active in the last minute), as the apps add them (radio_crestin/services/overview.py).
- Days, hours and songs: the listening days (radio_crestin/services/listening_days.py), filled from the now-playing
  history once a day is over, so today has no numbers until tomorrow. A count stands until the station's next
  report, at most 30 minutes. A station's average is its time-weighted count while it reported one; several
  stations together add their averages (their listeners at the same moment); listening hours add listeners × time;
  the peak is the most listeners one station had at once. A day the roll-ups have filled is a number for every
  station, 0 when it had no listeners (or didn't exist yet); a day they haven't (today, or before they began) is a
  gap, and a period is compared with the one before only when the roll-ups hold that one from its first day.
- Reviews: the verified reviews (those the apps show) a song got on the owner's stations.

The stations shown: all of the owner's, or the one the home page's URL names (`?station=<id>`). Days are cached per
set of stations and range a few minutes (overview_cache.kept), left behind as soon as new days are filled.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.db.models import Avg, Count, FloatField, IntegerField, Max, Min, OuterRef, Q, Subquery, Sum, Value, Window
from django.db.models.functions import Cast, Coalesce, NullIf
from django.http import Http404
from django.utils import timezone

from superapp.apps.admin_portal.ui.dashboard import Rows
from superapp.apps.admin_portal.ui.dashboard.periods import HOUR, bucket_start, local_midnight
from superapp.apps.radio_crestin.models import (
    ListeningSessions, Reviews, StationListeningDay, Stations, StationSongDay,
)
from superapp.apps.radio_crestin.services import listening_days, overview, overview_cache, station_owners, uptime
from superapp.apps.radio_crestin.services.overview import Metric

from ..access import owner_for

NOW_SECONDS = 60
DAYS_SECONDS = 300
STATION = 'station'  # the home page's ?station=<id>: one of the owner's stations; none (or "all"): all of them
ALL = 'all'
AVERAGE, HOURS, PEAK, PLAYS = 'average', 'hours', 'peak', 'plays'
LISTENER_KINDS = (AVERAGE, HOURS, PEAK)  # their buckets without a listener count are gaps
LISTED = 5


# ---------------------------------------------------------------------------------------------------------------------
# Whose stations


def owned_stations(request) -> list[Stations]:
    """The signed-in station owner's enabled stations (none for anyone else)."""
    owner = owner_for(request)
    return station_owners.stations_of(owner) if owner is not None else []


def chosen_station(request, owned: list[Stations] | None = None) -> Stations | None:
    """The station the URL names (`?station=<id>`: one of the owner's, 404 for any other), or the only one; None: all
    of them. Only the URL chooses: a visit without it shows them all."""
    owned = owned_stations(request) if owned is None else owned
    value = request.GET.get(STATION, '')
    if value and value != ALL:
        found = next((station for station in owned if str(station.pk) == value), None)
        if found is None:
            raise Http404
        return found
    return owned[0] if len(owned) == 1 else None


def shown_stations(request) -> list[Stations]:
    owned = owned_stations(request)
    chosen = chosen_station(request, owned)
    return [chosen] if chosen else owned


def _ids(stations) -> tuple[int, ...]:
    return tuple(sorted(station.pk for station in stations))


# ---------------------------------------------------------------------------------------------------------------------
# Listeners now


@dataclass(frozen=True)
class Now:
    reported: int | None  # the station's own count, reported in the last hour
    ours: int  # listening through Radio Creștin's stream

    @property
    def total(self) -> int | None:
        return None if self.reported is None and not self.ours else (self.reported or 0) + self.ours


def listening_now(stations) -> dict[int, Now]:
    """Each station's listeners now (one query), kept a minute."""
    ids = _ids(stations)
    return overview_cache.kept(f'partners:now:{ids}', NOW_SECONDS, lambda: _listening_now(ids))


def _listening_now(ids) -> dict[int, Now]:
    now = timezone.now()
    ours = (
        ListeningSessions.objects.filter(station_id=OuterRef('pk'), is_active=True,
                                         last_activity__gte=now - overview.LIVE_SESSION)
        .order_by().values('station_id').annotate(n=Count('pk')).values('n')
    )
    rows = Stations.objects.filter(pk__in=ids).values(
        'pk', 'latest_station_now_playing__listeners', 'latest_station_now_playing__updated_at',
    ).annotate(ours=Coalesce(Subquery(ours, output_field=IntegerField()), Value(0)))
    fresh = now - overview.FRESH_REPORT
    found = {}
    for row in rows:
        reported, updated = row['latest_station_now_playing__listeners'], row['latest_station_now_playing__updated_at']
        found[row['pk']] = Now(reported if updated is not None and updated >= fresh else None, row['ours'])
    return found


def total_now(now: dict[int, Now]) -> Now:
    reported = [value.reported for value in now.values() if value.reported is not None]
    return Now(sum(reported) if reported else None, sum(value.ours for value in now.values()))


# ---------------------------------------------------------------------------------------------------------------------
# Days


@dataclass(frozen=True)
class Day:
    """One station's listening day (StationListeningDay), as the numbers below read it."""

    station_id: int
    day: date
    listener_seconds: int
    reported_seconds: int
    peak: int | None
    plays: int
    listener_seconds_by_hour: tuple[int, ...]
    reported_seconds_by_hour: tuple[int, ...]


def days_of(stations, first: date, last: date) -> list[Day]:
    """The stations' days from `first` to `last` (one query), kept a few minutes."""
    ids = _ids(stations)
    if not ids or first > last:
        return []
    return overview_cache.kept(f'partners:days:{ids}:{first}:{last}', DAYS_SECONDS,
                               lambda: _days(ids, first, last), overview_cache.LISTENING)


def _days(ids, first, last) -> list[Day]:
    rows = StationListeningDay.objects.filter(station_id__in=ids, day__gte=first, day__lte=last).order_by('day')
    return [
        Day(row.station_id, row.day, row.listener_seconds, row.reported_seconds, row.peak_listeners, row.plays,
            tuple(row.listener_seconds_by_hour or ()), tuple(row.reported_seconds_by_hour or ()))
        for row in rows
    ]


@dataclass(frozen=True)
class Filled:
    """The days the roll-ups hold, every station's at once: from the first they filled (the backfill's) to the last."""

    first: date
    last: date

    def holds(self, day: date) -> bool:
        return self.first <= day <= self.last


def filled() -> Filled | None:
    """The days the roll-ups hold (one query, kept with the days); None before the first."""
    found = overview_cache.kept('partners:filled', DAYS_SECONDS, _filled_days, overview_cache.LISTENING)
    return Filled(*(date.fromisoformat(day) for day in found.split('/'))) if found else None


def holds_days(window) -> bool:
    """Whether the roll-ups hold a day of the window: its listener numbers are known, or known to be missing."""
    days, (first, last) = filled(), day_range(window.start, window.end)
    return days is not None and first <= days.last and last >= days.first


def _filled_days() -> str:
    found = StationListeningDay.objects.aggregate(first=Min('day'), last=Max('day'))
    return f"{found['first']}/{found['last']}" if found['last'] else ''  # '' (not None) is kept too


def _filled(moment: datetime, days: Filled | None) -> bool:
    """Whether the bucket starting at `moment` is a filled day: its numbers are numbers, 0 when there were none."""
    return days is not None and days.holds(listening_days.local_day(moment))


def _zero_if_filled(value, moment: datetime, days: Filled | None):
    return 0 if value is None and _filled(moment, days) else value


def day_range(start: datetime, end: datetime) -> tuple[date, date]:
    """The calendar days of [start, end), in the current time zone (the dashboard's dates)."""
    return timezone.localtime(start).date(), timezone.localtime(end - timedelta(microseconds=1)).date()


def listening_hours(listener_seconds: float) -> float:
    """Listener-seconds as hours: whole from 10, one decimal under."""
    hours = listener_seconds / 3600
    return round(hours) if hours >= 10 else round(hours, 1)


def _ratio(listener_seconds: float, reported_seconds: float) -> float | None:
    return listener_seconds / reported_seconds if reported_seconds else None


def _rounded(value: float | None) -> int | None:
    return round(value) if value is not None else None


def _added(values) -> float | None:
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def measure(days: list[Day], kind: str) -> float | int | None:
    """One number of a set of days (None when there is none): the average (each station's time-weighted, added),
    listening hours, the peak (one station's), or the songs played."""
    if not days:
        return None
    if kind == HOURS:
        return listening_hours(sum(day.listener_seconds for day in days))
    if kind == PLAYS:
        return sum(day.plays for day in days)
    if kind == PEAK:
        return max((day.peak for day in days if day.peak is not None), default=None)
    by_station: dict[int, list[Day]] = {}
    for day in days:
        by_station.setdefault(day.station_id, []).append(day)
    return _rounded(_added(
        _ratio(sum(day.listener_seconds for day in found), sum(day.reported_seconds for day in found))
        for found in by_station.values()
    ))


def _hour_measure(hours: list[tuple[int, int, int]], kind: str) -> float | int | None:
    """`measure` of (station, listener seconds, reported seconds) of one hour: only the average and the hours."""
    if not hours or kind not in (AVERAGE, HOURS):
        return None
    if kind == HOURS:
        return listening_hours(sum(seconds for _station, seconds, _reported in hours))
    by_station: dict[int, list[int]] = {}
    for station, seconds, reported in hours:
        totals = by_station.setdefault(station, [0, 0])
        totals[0] += seconds
        totals[1] += reported
    return _rounded(_added(_ratio(seconds, reported) for seconds, reported in by_station.values()))


def _bucketed(days: list[Day], interval: str, kind: str) -> dict[datetime, float | int | None]:
    """`measure` per bucket of the dashboard's interval; an hour's from the days' hours of the day (Bucharest)."""
    if interval != HOUR:
        groups: dict[datetime, list[Day]] = {}
        for day in days:
            groups.setdefault(bucket_start(local_midnight(day.day), interval), []).append(day)
        return {bucket: measure(found, kind) for bucket, found in groups.items()}
    hours: dict[datetime, list[tuple[int, int, int]]] = {}
    for day in days:
        for hour, (seconds, reported) in enumerate(zip(day.listener_seconds_by_hour, day.reported_seconds_by_hour,
                                                       strict=False)):
            moment = datetime.combine(day.day, time(hour), listening_days.DAY_TIME_ZONE)
            hours.setdefault(bucket_start(moment, HOUR), []).append((day.station_id, seconds, reported))
    return {bucket: _hour_measure(found, kind) for bucket, found in hours.items()}


def _counted_buckets(days: list[Day], interval: str) -> set[datetime]:
    """The buckets in which a station's server sent a listener count (its listener numbers there are numbers)."""
    if interval != HOUR:
        return {bucket_start(local_midnight(day.day), interval) for day in days if day.reported_seconds}
    return {bucket_start(datetime.combine(day.day, time(hour), listening_days.DAY_TIME_ZONE), HOUR)
            for day in days for hour, reported in enumerate(day.reported_seconds_by_hour) if reported}


def metric(stations, window, kind: str) -> Metric:
    """One number over the dashboard's window, per bucket, and the same for the period it is compared with. A
    listener bucket (average, hours, the peak) is a number where the stations' servers sent a count, 0 when nobody
    listened, and a gap where they sent none; songs played are a number on every filled day. A bucket the roll-ups
    don't hold (today, before they began) is a gap, and the value is None when the whole window is such. The period
    before is compared only when the roll-ups hold it from its first day, and only its buckets whose counterpart is
    filled count, so a week with today in it compares with the same six days before."""
    days = filled()
    first, last = day_range(window.start, window.end)
    current = days_of(stations, first, last)
    per_bucket = _bucketed(current, window.interval, kind)
    buckets = window.buckets()
    listener = kind in LISTENER_KINDS

    def point(found, bucket, counted):
        if listener:
            return found.get(bucket) if bucket in counted else None
        return _zero_if_filled(found.get(bucket), bucket, days)

    counted_now = _counted_buckets(current, window.interval) if listener else set()
    points = [(bucket, point(per_bucket, bucket, counted_now)) for bucket in buckets]
    value = measure(current, kind)
    if value is None and any(_filled(bucket, days) for bucket in buckets):
        value = 0
    if not window.compared or value is None:
        return Metric(value, None, points)
    compare_first, compare_last = day_range(window.compare_start, window.compare_end)
    if compare_first < days.first:
        return Metric(value, None, points)  # the period before began before the roll-ups: unknown, not zero
    earlier = days_of(stations, compare_first, compare_last)
    earlier_per_bucket = _bucketed(earlier, window.interval, kind)
    pairs = list(zip(buckets, window.compare_buckets(), strict=False))
    counted = {then for bucket, then in pairs if _filled(bucket, days)}
    kept = [day for day in earlier if _bucket_of(day, window.interval) in counted] if window.interval != HOUR else earlier
    counted_then = _counted_buckets(earlier, window.interval) if listener else set()
    compare_points = [(bucket, point(earlier_per_bucket, then, counted_then)) for bucket, then in pairs]
    previous = measure(kept, kind)
    return Metric(value, 0 if previous is None else previous, points, compare_points)


def reported(stations, window) -> bool:
    """Whether the stations' servers reported a listener count on any of the window's days (the days metric() reads:
    no other query). A day with counts and nobody listening reported 0; a station that never sends a count didn't."""
    return any(day.reported_seconds for day in days_of(stations, *day_range(window.start, window.end)))


def _bucket_of(day: Day, interval: str) -> datetime:
    return bucket_start(local_midnight(day.day), interval)


def by_hour(stations, window) -> list[int | None]:
    """Listeners on average at each hour of the day (0-23, Bucharest) over the window's days: 0 for an hour with
    counts and nobody listening, None (a gap) for one without counts."""
    days = days_of(stations, *day_range(window.start, window.end))
    hours = []
    for hour in range(listening_days.HOURS):
        found = [(day.station_id, day.listener_seconds_by_hour[hour], day.reported_seconds_by_hour[hour])
                 for day in days if len(day.reported_seconds_by_hour) > hour]
        hours.append(_hour_measure(found, AVERAGE))
    return hours


def busiest_span(hours: list[int | None], length: int = 4) -> tuple[int, int] | None:
    """The `length` hours of the day in a row with the most listeners (start, end hour; end 24 is midnight); of
    several as busy, the middle one (a lone busy hour sits inside its span, not at an end)."""
    if not any(hours):
        return None
    sums = [sum(value or 0 for value in hours[start:start + length]) for start in range(len(hours) - length + 1)]
    busiest_starts = [start for start, total in enumerate(sums) if total == max(sums)]
    start = busiest_starts[len(busiest_starts) // 2]
    return start, start + length


def busiest(hours: list[int | None], shown: int = 3) -> list[int]:
    """The hours of the day with the most listeners, the busiest first."""
    ranked = sorted(((value, hour) for hour, value in enumerate(hours) if value), reverse=True)
    return [hour for _value, hour in ranked[:shown]]


@dataclass(frozen=True)
class StationNumbers:
    pk: int
    title: str
    thumbnail_url: str
    now: int | None
    average: int | None
    peak: int | None
    hours: float | None
    uptime: float | None  # percent (radio_crestin services/uptime.py)


def per_station(stations, window) -> list[StationNumbers]:
    """Each station's numbers over the window, the most listened first."""
    days = days_of(stations, *day_range(window.start, window.end))
    now = listening_now(stations)
    up = {row.pk: row.percent for row in uptime.per_station([station.pk for station in stations], window.start,
                                                              window.end)}
    rows = []
    for station in stations:
        found = [day for day in days if day.station_id == station.pk]
        rows.append(StationNumbers(station.pk, station.title, station.thumbnail_url or '', now[station.pk].total
                                   if station.pk in now else None, measure(found, AVERAGE), measure(found, PEAK),
                                   measure(found, HOURS), up.get(station.pk)))
    return sorted(rows, key=lambda row: (-(row.average or 0), row.title))


# ---------------------------------------------------------------------------------------------------------------------
# Songs


@dataclass(frozen=True)
class Played:
    pk: int
    name: str
    artist: str
    thumbnail_url: str
    plays: int


def top_songs(stations, window, shown: int = LISTED) -> Rows:
    """The songs most played on the stations in the window's days (one query). Only songs with an artist, as the
    staff Overview's: station names, jingles and shows come without one."""
    first, last = day_range(window.start, window.end)
    rows = list(
        StationSongDay.objects.filter(station_id__in=_ids(stations), day__gte=first, day__lte=last,
                                      song__artist__isnull=False)
        .values('song_id', 'song__name', 'song__artist__name', 'song__thumbnail_url')
        .annotate(plays=Sum('plays'), in_all=Window(Count('song_id')))
        .filter(plays__gt=0).order_by('-plays', 'song__name')[:shown]
    )
    return Rows([Played(row['song_id'], row['song__name'], row['song__artist__name'] or '',
                        row['song__thumbnail_url'] or '', row['plays']) for row in rows],
                rows[0]['in_all'] if rows else 0)


def song_period(days: int, today: date | None = None) -> tuple[date, date]:
    """The `days` days that ended yesterday (the songs' days are filled once a day is over)."""
    last = (today or listening_days.local_day(timezone.now())) - timedelta(days=1)
    return last - timedelta(days=days - 1), last


def songs_played(queryset, station_ids, first: date, last: date):
    """Songs (`queryset`) played on the stations from `first` to `last`, each with its plays, its listeners while it
    played (listener and reported seconds), and its verified reviews on the stations: how many, their average stars."""
    played = Q(station_days__station_id__in=station_ids, station_days__day__gte=first, station_days__day__lte=last)
    reviews = Reviews.objects.filter(station_id__in=station_ids, song_id=OuterRef('pk'), verified=True).order_by()
    return (
        queryset.annotate(
            plays=Sum('station_days__plays', filter=played),
            listener_seconds=Sum('station_days__listener_seconds', filter=played),
            reported_seconds=Sum('station_days__reported_seconds', filter=played),
            reviews_count=Coalesce(Subquery(reviews.values('song_id').annotate(n=Count('pk')).values('n')), Value(0)),
            stars=Subquery(reviews.values('song_id').annotate(average=Avg('stars')).values('average')),
        )
        .filter(plays__gt=0)
        .annotate(
            # For sorting: the listeners while it played, and the stars with "no review" below every rating.
            average=Cast('listener_seconds', FloatField()) / NullIf('reported_seconds', 0),
            stars_rank=Coalesce('stars', Value(-1.0), output_field=FloatField()),
        )
    )


def average_listeners(song) -> int | None:
    """A row of `songs_played`: its listeners on average while it played."""
    return _rounded(getattr(song, 'average', None))


@dataclass(frozen=True)
class SongOnStation:
    station_id: int
    title: str
    plays: int
    average: int | None


def song_on_stations(song_id: int, stations, first: date, last: date) -> list[SongOnStation]:
    """A song's plays and listeners on each of the stations (one query), the most played first."""
    rows = (
        StationSongDay.objects.filter(song_id=song_id, station_id__in=_ids(stations), day__gte=first, day__lte=last)
        .values('station_id', 'station__title')
        .annotate(plays=Sum('plays'), listener_seconds=Sum('listener_seconds'), reported_seconds=Sum('reported_seconds'))
        .order_by('-plays', 'station__title')
    )
    return [SongOnStation(row['station_id'], row['station__title'], row['plays'],
                          _rounded(_ratio(row['listener_seconds'], row['reported_seconds']))) for row in rows]


@dataclass(frozen=True)
class Review:
    pk: int
    stars: int
    message: str
    station: str
    created_at: datetime


def latest_reviews(song_id: int, stations, shown: int = LISTED) -> Rows:
    """A song's latest verified reviews on the stations, and how many there are (one query): stars, words, station,
    date; never who wrote it."""
    rows = list(
        Reviews.objects.filter(song_id=song_id, station_id__in=_ids(stations), verified=True)
        .annotate(in_all=Window(Count('pk')))
        .order_by('-created_at').values('pk', 'stars', 'message', 'station__title', 'created_at', 'in_all')[:shown]
    )
    return Rows([Review(row['pk'], row['stars'], (row['message'] or '').strip(), row['station__title'],
                        row['created_at']) for row in rows], rows[0]['in_all'] if rows else 0)


__all__ = [
    'ALL', 'AVERAGE', 'HOURS', 'PEAK', 'PLAYS', 'busiest', 'busiest_span', 'by_hour', 'chosen_station', 'days_of', 'holds_days',
    'filled', 'latest_reviews', 'listening_now', 'metric', 'owned_stations', 'per_station', 'reported',
    'shown_stations', 'song_on_stations',
    'song_period', 'songs_played', 'top_songs', 'total_now',
]

