"""The numbers of the portal's "Statistici" (a station owner's own stations only): listeners now, per day and per hour
of the day, and the songs played with their reviews. Aggregates only: nothing about one listener (no device, IP,
email or browser) is read or shown.

Where they come from:
- Now: the station's own count (its latest report, if from the last hour) plus the listeners of Radio Creștin's
  stream (sessions active in the last minute), as the apps add them (radio_crestin/services/overview.py).
- Days, hours and songs: the listening days (radio_crestin/services/listening_days.py), filled from the
  now-playing history once a day is over: periods end yesterday. A count stands until the station's next report,
  at most 30 minutes. The average is the time-weighted count while the station reported one; several stations
  together add their averages (their listeners at the same moment); listening hours add listeners × time.
- Reviews: the verified reviews (as the apps show them) the song got on the owner's stations, all of them.

Each result is cached per owner a few minutes (overview_cache.kept), and left behind when new days are filled or a
review changes.
"""
import math
from dataclasses import dataclass
from datetime import date, timedelta

from django.db.models import Avg, Count, F, IntegerField, OuterRef, Q, Subquery, Sum, Value, Window
from django.db.models.functions import Coalesce, RowNumber
from django.utils import timezone

from superapp.apps.radio_crestin.models import (
    ListeningSessions, Reviews, StationListeningDay, Stations, StationSongDay,
)
from superapp.apps.radio_crestin.services import listening_days, overview, overview_cache

PERIODS = (7, 30)
DEFAULT_DAYS = 7
NOW_SECONDS = 60
PERIOD_SECONDS = 300
SONGS_PER_PAGE = 25
LATEST_REVIEWS = 3
SORTS = {
    'plays': ('-plays', F('stars').desc(nulls_last=True), 'name'),
    'rating': (F('stars').desc(nulls_last=True), '-reviews', '-plays', 'name'),
    'reviews': ('-reviews', F('stars').desc(nulls_last=True), '-plays', 'name'),
}
DEFAULT_SORT = 'plays'


@dataclass(frozen=True)
class Period:
    days: int
    first: date
    last: date

    @property
    def dates(self) -> list[date]:
        return [self.first + timedelta(days=offset) for offset in range(self.days)]


def period(days: int, today: date | None = None) -> Period:
    """The `days` days that ended yesterday (today is filled after midnight)."""
    last = (today or listening_days.local_day(timezone.now())) - timedelta(days=1)
    return Period(days, last - timedelta(days=days - 1), last)


def days_from(value) -> int:
    try:
        days = int(value)
    except (TypeError, ValueError):
        return DEFAULT_DAYS
    return days if days in PERIODS else DEFAULT_DAYS


def _key(name: str, owner_id: int, stations: list[Stations], *parts) -> str:
    ids = ','.join(str(station.pk) for station in stations)
    return ':'.join(['partners:stats', name, str(owner_id), ids, *map(str, parts)])


# ---------------------------------------------------------------------------------------------------------------------
# Listeners now


def listening_now(owner_id: int, stations: list[Stations]) -> dict[int, int | None]:
    """Each station's listeners now (None: no count from the last hour and nobody on our stream), kept a minute."""
    return overview_cache.kept(_key('now', owner_id, stations), NOW_SECONDS, lambda: _listening_now(stations))


def _listening_now(stations: list[Stations]) -> dict[int, int | None]:
    now = timezone.now()
    ours = (
        ListeningSessions.objects.filter(station_id=OuterRef('pk'), is_active=True,
                                         last_activity__gte=now - overview.LIVE_SESSION)
        .order_by().values('station_id').annotate(n=Count('pk')).values('n')
    )
    fresh = now - overview.FRESH_REPORT
    rows = Stations.objects.filter(pk__in=[station.pk for station in stations]).values(
        'pk', 'latest_station_now_playing__listeners', 'latest_station_now_playing__updated_at',
    ).annotate(ours=Coalesce(Subquery(ours, output_field=IntegerField()), Value(0)))
    found = {}
    for row in rows:
        reported = row['latest_station_now_playing__listeners']
        updated = row['latest_station_now_playing__updated_at']
        if reported is None or updated is None or updated < fresh:
            found[row['pk']] = row['ours'] or None
        else:
            found[row['pk']] = reported + row['ours']
    return found


def total(values) -> int | None:
    known = [value for value in values if value is not None]
    return sum(known) if known else None


# ---------------------------------------------------------------------------------------------------------------------
# A period's audience


@dataclass(frozen=True)
class Day:
    day: date
    average: int | None  # listeners on average that day (None: no count)
    peak: int | None
    hours: float  # listening hours


@dataclass(frozen=True)
class StationAudience:
    pk: int
    average: int | None
    peak: int | None
    peak_day: date | None
    hours: float
    plays: int


@dataclass(frozen=True)
class Audience:
    period: Period
    average: int | None
    hours: float
    plays: int
    days: list[Day]
    by_hour: list[int | None]  # listeners on average at each hour of the day (Bucharest), 0-23
    stations: dict[int, StationAudience]
    first_day: date | None  # the first day with numbers in the period

    @property
    def has_days(self) -> bool:
        return self.first_day is not None

    @property
    def has_counts(self) -> bool:
        return self.average is not None

    @property
    def busiest_hours(self) -> list[int]:
        """The three hours of the day with the most listeners, the busiest first."""
        ranked = sorted((value, hour) for hour, value in enumerate(self.by_hour) if value)
        return [hour for _value, hour in reversed(ranked[-3:])]


def audience(owner_id: int, stations: list[Stations], days: int) -> Audience:
    window = period(days)
    return overview_cache.kept(_key('audience', owner_id, stations, days, window.last), PERIOD_SECONDS,
                               lambda: _audience(stations, window), overview_cache.LISTENING)


def _ratio(listener_seconds: float, reported_seconds: float) -> float | None:
    return listener_seconds / reported_seconds if reported_seconds else None


def _audience(stations: list[Stations], window: Period) -> Audience:
    """One query: the stations' days in the period."""
    rows = list(StationListeningDay.objects.filter(
        station_id__in=[station.pk for station in stations], day__gte=window.first, day__lte=window.last,
    ).order_by('day', 'station_id'))
    by_day: dict[date, list[StationListeningDay]] = {}
    by_station: dict[int, list[StationListeningDay]] = {}
    for row in rows:
        by_day.setdefault(row.day, []).append(row)
        by_station.setdefault(row.station_id, []).append(row)

    days = []
    for day in window.dates:
        found = by_day.get(day, [])
        averages = [_ratio(row.listener_seconds, row.reported_seconds) for row in found]
        days.append(Day(
            day, _rounded(total(averages)), max((row.peak_listeners for row in found if row.peak_listeners is not None),
                                                default=None),
            sum(row.listener_seconds for row in found) / 3600,
        ))

    station_audiences = {pk: _station_audience(pk, found) for pk, found in by_station.items()}
    hourly = [total(_station_hour(found, hour) for found in by_station.values()) for hour in range(listening_days.HOURS)]
    return Audience(
        period=window,
        average=_rounded(total(_ratio(sum(r.listener_seconds for r in found), sum(r.reported_seconds for r in found))
                               for found in by_station.values())),
        hours=sum(row.listener_seconds for row in rows) / 3600,
        plays=sum(row.plays for row in rows),
        days=days,
        by_hour=[_rounded(value) for value in hourly],
        stations=station_audiences,
        first_day=rows[0].day if rows else None,
    )


def _station_audience(pk: int, found: list[StationListeningDay]) -> StationAudience:
    peaked = max((row for row in found if row.peak_listeners is not None), key=lambda row: row.peak_listeners,
                 default=None)
    return StationAudience(
        pk=pk,
        average=_rounded(_ratio(sum(row.listener_seconds for row in found), sum(row.reported_seconds for row in found))),
        peak=peaked.peak_listeners if peaked else None,
        peak_day=peaked.day if peaked else None,
        hours=sum(row.listener_seconds for row in found) / 3600,
        plays=sum(row.plays for row in found),
    )


def _station_hour(found: list[StationListeningDay], hour: int) -> float | None:
    """One station's average at `hour` of the day over its days."""
    listener_seconds = sum(row.listener_seconds_by_hour[hour] for row in found if row.listener_seconds_by_hour)
    reported_seconds = sum(row.reported_seconds_by_hour[hour] for row in found if row.reported_seconds_by_hour)
    return _ratio(listener_seconds, reported_seconds)


def _rounded(value: float | None) -> int | None:
    return round(value) if value is not None else None


# ---------------------------------------------------------------------------------------------------------------------
# Songs


@dataclass(frozen=True)
class Review:
    stars: int
    message: str
    created_at: object
    station: str


@dataclass(frozen=True)
class SongRow:
    pk: int
    name: str
    artist: str
    thumbnail_url: str
    plays: int
    average: int | None  # listeners on average while it played
    reviews: int
    stars: float | None
    latest: tuple[Review, ...] = ()


@dataclass(frozen=True)
class SongsPage:
    period: Period
    rows: list[SongRow]
    count: int  # songs in all
    number: int
    pages: int

    @property
    def has_previous(self) -> bool:
        return self.number > 1

    @property
    def has_next(self) -> bool:
        return self.number < self.pages

    @property
    def first_index(self) -> int:
        return (self.number - 1) * SONGS_PER_PAGE + 1 if self.rows else 0

    @property
    def last_index(self) -> int:
        return self.first_index + len(self.rows) - 1 if self.rows else 0


def sort_from(value) -> str:
    return value if value in SORTS else DEFAULT_SORT


def songs(owner_id: int, stations: list[Stations], days: int, search: str = '', sort: str = DEFAULT_SORT,
          page: int = 1) -> SongsPage:
    window = period(days)
    key = _key('songs', owner_id, stations, days, window.last, sort, page, search.casefold())
    return overview_cache.kept(key, PERIOD_SECONDS, lambda: _songs(stations, window, search, sort, page),
                               overview_cache.LISTENING, overview_cache.REVIEWS)


def _songs(stations: list[Stations], window: Period, search: str, sort: str, page: int) -> SongsPage:
    """Three queries: how many songs, the page's songs (with their reviews' count and average) and their latest
    reviews."""
    ids = [station.pk for station in stations]
    played = StationSongDay.objects.filter(station_id__in=ids, day__gte=window.first, day__lte=window.last)
    if search:
        played = played.filter(Q(song__name__icontains=search) | Q(song__artist__name__icontains=search))
    reviews = Reviews.objects.filter(station_id__in=ids, song_id=OuterRef('song_id'), verified=True).order_by()
    songs_played = played.values('song_id').annotate(plays=Sum('plays')).filter(plays__gt=0)
    count = songs_played.count()  # without the reviews' subqueries
    pages = max(math.ceil(count / SONGS_PER_PAGE), 1)
    number = min(page, pages)
    rows = (
        songs_played
        .annotate(
            name=F('song__name'), artist=F('song__artist__name'), thumbnail_url=F('song__thumbnail_url'),
            listener_seconds=Sum('listener_seconds'), reported_seconds=Sum('reported_seconds'),
            reviews=Coalesce(Subquery(reviews.values('song_id').annotate(n=Count('pk')).values('n')), Value(0)),
            stars=Subquery(reviews.values('song_id').annotate(average=Avg('stars')).values('average')),
        )
        .order_by(*SORTS[sort])
    )
    page_rows = list(rows[(number - 1) * SONGS_PER_PAGE:number * SONGS_PER_PAGE])
    latest = _latest_reviews(ids, [row['song_id'] for row in page_rows if row['reviews']], several=len(ids) > 1)
    return SongsPage(
        period=window,
        rows=[
            SongRow(
                pk=row['song_id'], name=row['name'], artist=row['artist'] or '', thumbnail_url=row['thumbnail_url'] or '',
                plays=row['plays'], average=_rounded(_ratio(row['listener_seconds'], row['reported_seconds'])),
                reviews=row['reviews'], stars=round(row['stars'], 1) if row['stars'] is not None else None,
                latest=tuple(latest.get(row['song_id'], ())),
            )
            for row in page_rows
        ],
        count=count, number=number, pages=pages,
    )


def _latest_reviews(station_ids: list[int], song_ids: list[int], several: bool) -> dict[int, list[Review]]:
    """The latest LATEST_REVIEWS verified reviews of each song on the stations (one query): stars, words, date and,
    for an owner of several stations, the station; nothing about the listener."""
    if not song_ids:
        return {}
    rows = (
        Reviews.objects.filter(station_id__in=station_ids, song_id__in=song_ids, verified=True)
        .annotate(rank=Window(RowNumber(), partition_by=[F('song_id')], order_by=F('created_at').desc()))
        .filter(rank__lte=LATEST_REVIEWS)
        .order_by('song_id', 'rank')
        .values('song_id', 'stars', 'message', 'created_at', 'station__title')
    )
    found: dict[int, list[Review]] = {}
    for row in rows:
        found.setdefault(row['song_id'], []).append(Review(
            row['stars'], (row['message'] or '').strip(), row['created_at'], row['station__title'] if several else '',
        ))
    return found

