"""The numbers of the admin's Overview (/portal/, overview_widgets.py): one aggregate query per widget, returned as plain data
that overview_widgets.py draws. What each number is made of:

- Stations: enabled stations (`disabled=False`) and their issues (services/station_health.py), from each station's
  latest uptime report and now-playing row.
- Listening now: Radio Creștin's own listeners (HLS sessions active in the last minute, `ListeningSessions`, which
  holds only live sessions) plus the listeners the stations' own stream servers report (`StationsNowPlaying.listeners`
  of reports from the last hour). The apps' "listeners" add the same two.
- Listeners over a period: the stations' own counts from the now-playing history (`StationsNowPlayingHistory`) and
  Radio Creștin's HLS listeners from the minutes recorded (`HlsListenerMinute`, services/hls_listeners.py), apart
  and together. Both are kept NOW_PLAYING_HISTORY_RETENTION_DAYS (7 by default): a window or comparison reaching
  further back shows gaps, never zeros, and so do the buckets before the HLS recording began.
- Songs played, top songs: the now-playing history. A play is one song start on one station (a song row and its
  listener-count rows share the start), known song or not.
- New songs: songs created in the period (scrapers and pods create a song the first time they hear it).
"""

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.db.models import Avg, Case, Count, F, Max, Q, Subquery, Sum, Value, When
from django.db.models import Window as Over
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Coalesce, Lower, Trunc
from django.utils import timezone
from django.utils.translation import gettext as _

from superapp.apps.admin_portal.ui.dashboard import Rows
from superapp.apps.admin_portal.ui.dashboard.periods import Window, next_bucket

from ..models import (
    Agreement, Announcement, AnnouncementStatus, AppUsers, ContactMessage, ListeningSessions, PushSchedule, Reviews,
    Songs, Stations, StationsNowPlayingHistory,
)
from ..models.agreements import AgreementStatus
from ..models.contact_messages import CLOSED_STATUSES, ContactStatus
from . import hls_listeners, station_health
from .all_clear import AllClear

LISTED = 5  # rows a list widget shows
LIVE_SESSION = timedelta(minutes=1)  # an HLS session counts as listening while active this recently (the apps' count)
FRESH_REPORT = timedelta(hours=1)  # a station's listener count counts while reported this recently

type Points = list[tuple[datetime, float | int | None]]


def history_kept_since(now: datetime | None = None) -> datetime:
    """The oldest moment the now-playing history still holds (tasks/delete_old_now_playing_history.py)."""
    days = int(os.getenv('NOW_PLAYING_HISTORY_RETENTION_DAYS', '7'))
    return (now or timezone.now()) - timedelta(days=days)


# ---------------------------------------------------------------------------------------------------------------------
# Metrics over the window


@dataclass(frozen=True)
class Metric:
    """A metric card's numbers: the window's value and the compared period's (None when not compared or not kept),
    and both per bucket."""

    value: float | int | None
    previous: float | int | None
    points: Points
    compare_points: Points = field(default_factory=list)
    # A listener metric's two parts, per bucket (`points` is their total): the stations' servers, our HLS listeners.
    servers: Points = field(default_factory=list)
    hls: Points = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not any(y for _x, y in self.points) and not any(y for _x, y in self.compare_points)

    @property
    def unknown(self) -> bool:
        """No bucket has a number, not even 0: the period is no longer kept."""
        return all(y is None for _x, y in self.points) and all(y is None for _x, y in self.compare_points)


def _series(totals: dict[datetime, float], window: Window, kept_since: datetime | None) -> tuple[Points, Points]:
    """The window's buckets and the compared period's at the same positions. A bucket that ended before `kept_since`
    (the data is no longer kept) is a gap, not a zero; a comparison that starts before it is left out."""
    def at(bucket: datetime) -> float | int | None:
        if kept_since is not None and next_bucket(bucket, window.interval) <= kept_since:
            return None
        return totals.get(bucket, 0)

    current = [(bucket, at(bucket)) for bucket in window.buckets()]
    if not window.compared or (kept_since is not None and window.compare_start < kept_since):
        return current, []
    return current, [(bucket, at(then)) for bucket, then in zip(window.buckets(), window.compare_buckets(), strict=False)]


def _summed(totals: dict[datetime, float], window: Window, kept_since: datetime | None = None) -> Metric:
    current, compared = _series(totals, window, kept_since)
    return Metric(
        value=sum(y for _x, y in current if y is not None),
        previous=sum(y for _x, y in compared if y is not None) if compared else None,
        points=current,
        compare_points=compared,
    )


def _averaged(totals: dict[datetime, float], window: Window, kept_since: datetime | None = None) -> Metric:
    """The mean of the buckets that have data (a quiet bucket is not a zero audience); 0 when every kept bucket is
    quiet, None when none is kept."""
    current, compared = _series(totals, window, kept_since)

    def mean(points: Points) -> float | None:
        values = [y for _x, y in points if y]
        if values:
            return round(sum(values) / len(values))
        return 0 if any(y is not None for _x, y in points) else None

    return Metric(mean(current), mean(compared) if compared else None, current, compared)


def _bucketed(queryset, window: Window, moment: str, **aggregate) -> dict[datetime, float]:
    """One query: the aggregate per bucket of the field `moment`, in the window and the period it is compared with."""
    rows = (
        queryset.filter(window.created_q(moment))
        .annotate(bucket=Trunc(moment, window.interval))
        .values('bucket').annotate(**aggregate).order_by('bucket')
    )
    (name,) = aggregate
    return {row['bucket']: row[name] or 0 for row in rows}


def _summed_per_station(queryset, window: Window, moment, aggregate) -> dict[datetime, float]:
    """One query: `aggregate` per bucket and station, added up across stations per bucket."""
    rows = (
        queryset.filter(window.created_q('timestamp'))
        .annotate(bucket=Trunc(moment, window.interval))
        .values('bucket', 'station_id').annotate(value=aggregate).order_by()
    )
    totals: dict[datetime, float] = {}
    for row in rows:
        totals[row['bucket']] = totals.get(row['bucket'], 0) + (row['value'] or 0)
    return totals


def _song_start():
    return Coalesce('song_started_at', 'timestamp')


def _mean(points: Points) -> float | None:
    """The mean of the buckets that have listeners (a quiet bucket is not a zero audience); 0 when every known bucket
    is quiet, None when none is known."""
    values = [y for _x, y in points if y]
    if values:
        return round(sum(values) / len(values))
    return 0 if any(y is not None for _x, y in points) else None


def _added(*values):
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def _listeners_by_bucket(window: Window) -> tuple[dict[datetime, float], dict[datetime, float]]:
    """(the stations' own counts: each station's average in a bucket, added up across stations; our HLS listeners on
    average over the minutes recorded in a bucket), in the window and the period it is compared with (one query)."""
    counts = (
        StationsNowPlayingHistory.objects.filter(window.created_q('timestamp'), listeners__isnull=False)
        .annotate(bucket=Trunc('timestamp', window.interval))
        .values('bucket', 'station_id').annotate(value=Avg('listeners')).order_by()
    )
    servers: dict[datetime, float] = {}
    hls: dict[datetime, float] = {}
    for row in counts.union(hls_listeners.total_by_bucket(window), all=True):
        if row['station_id'] is None:
            hls[row['bucket']] = row['value'] or 0
        else:
            servers[row['bucket']] = servers.get(row['bucket'], 0) + (row['value'] or 0)
    return servers, hls


def listeners(window: Window, now: datetime | None = None) -> Metric:
    """Listeners in each bucket: the stations' servers' counts (a bucket the history no longer keeps is a gap), our
    HLS listeners (a bucket without a recorded minute is a gap), and both together; the card's value is the average
    bucket of the total."""
    servers, hls = _listeners_by_bucket(window)
    servers_now, servers_then = _series({bucket: round(total) for bucket, total in servers.items()}, window,
                                        history_kept_since(now))

    def ours(bucket):
        return round(hls[bucket]) if bucket in hls else None

    hls_now = [(bucket, ours(bucket)) for bucket in window.buckets()]
    hls_then = [(bucket, ours(then)) for bucket, then in zip(window.buckets(), window.compare_buckets(),
                                                              strict=False)] if servers_then else []
    total_now = [(bucket, _added(count, streamed)) for (bucket, count), (_b, streamed) in zip(servers_now, hls_now,
                                                                                             strict=True)]
    total_then = [(bucket, _added(count, streamed)) for (bucket, count), (_b, streamed) in zip(servers_then, hls_then,
                                                                                              strict=True)]
    return Metric(_mean(total_now), _mean(total_then) if total_then else None, total_now, total_then,
                  servers=servers_now, hls=hls_now)


def songs_played(window: Window, now: datetime | None = None) -> Metric:
    """Song starts, known song or not (the history from before the catalogue's rebuild lost its songs), counted once
    per station and start, in the bucket the song started in (the listening days count them alike)."""
    plays = StationsNowPlayingHistory.objects.all()
    totals = _summed_per_station(plays, window, _song_start(), Count(_song_start(), distinct=True))
    return _summed(totals, window, history_kept_since(now))


def new_songs(window: Window) -> Metric:
    return _summed(_bucketed(Songs.objects.all(), window, 'created_at', count=Count('pk')), window)


def stations_with_song_info(window: Window, now: datetime | None = None) -> Metric:
    """How many stations reported a known song in each bucket (a drop is a scraper or pod outage); the card's value is
    the average bucket."""
    history = StationsNowPlayingHistory.objects.filter(song__isnull=False)
    totals = _bucketed(history, window, 'timestamp', stations=Count('station_id', distinct=True))
    return _averaged(totals, window, history_kept_since(now))


# ---------------------------------------------------------------------------------------------------------------------
# Now


@dataclass(frozen=True)
class StationCounts:
    enabled: int
    live: int
    down: int
    not_reporting: int

    @property
    def empty(self) -> bool:
        return not self.enabled


def station_counts(now: datetime | None = None) -> StationCounts:
    """Enabled stations by uptime: live (up and reporting), down, not reporting (one query)."""
    now = now or timezone.now()
    counts = Stations.objects.filter(disabled=False).aggregate(
        enabled=Count('pk'),
        down=Count('pk', filter=station_health.down_q()),
        not_reporting=Count('pk', filter=~station_health.down_q() & station_health.not_reporting_q(now)),
    )
    live = counts['enabled'] - counts['down'] - counts['not_reporting']
    return StationCounts(counts['enabled'], live, counts['down'], counts['not_reporting'])


@dataclass(frozen=True)
class StationIssue:
    pk: int
    title: str
    thumbnail_url: str
    issue: int
    since: datetime | None
    reason: str

    @property
    def label(self) -> str:
        return station_health.LABELS[self.issue]

    @property
    def tone(self) -> str:
        return station_health.TONES[self.issue]

    @property
    def lasted(self) -> str:
        """How long the issue has lasted ("2 h"), at the time it is drawn."""
        return station_health.lasted(self.since)


def stations_needing_attention(now: datetime | None = None, shown: int = LISTED) -> Rows | AllClear:
    """Enabled stations with an issue, the most serious first, then the most recent: the first `shown` and how many
    there are (one query); none: that all is well."""
    now = now or timezone.now()
    rows = (
        Stations.objects.filter(station_health.needs_attention_q(now))
        .annotate(
            issue=station_health.issue(now), since=station_health.issue_since(now),
            reason=KeyTextTransform('reason', 'latest_station_uptime__raw_data'), in_all=Over(Count('pk')),
        )
        .order_by('issue', F('since').desc(nulls_last=True), 'title')
        .values('pk', 'title', 'thumbnail_url', 'issue', 'since', 'reason', 'in_all')[:shown]
    )
    issues = [
        StationIssue(row['pk'], row['title'], row['thumbnail_url'] or '', row['issue'], row['since'], row['reason'] or '')
        for row in rows
    ]
    if not issues:
        return AllClear(_('No station needs attention'), _('Every enabled station is up, reporting and changing songs.'))
    return Rows(issues, rows[0]['in_all'])


@dataclass(frozen=True)
class ListeningNow:
    ours: int  # Radio Creștin's HLS listeners
    reported: int  # the stations' own counts

    @property
    def total(self) -> int:
        return self.ours + self.reported


def listening_now(now: datetime | None = None) -> ListeningNow:
    """Radio Creștin's live HLS listeners and the enabled stations' fresh listener counts (one query: the HLS count is
    a subquery of the stations' sum)."""
    now = now or timezone.now()
    ours = (
        ListeningSessions.objects.filter(is_active=True, last_activity__gte=now - LIVE_SESSION)
        .order_by().values('is_active').annotate(n=Count('pk')).values('n')
    )
    fresh = Q(latest_station_now_playing__updated_at__gte=now - FRESH_REPORT)
    counts = Stations.objects.filter(disabled=False).aggregate(
        reported=Sum('latest_station_now_playing__listeners', filter=fresh), ours=Max(Subquery(ours)),
    )
    return ListeningNow(ours=counts['ours'] or 0, reported=counts['reported'] or 0)


# ---------------------------------------------------------------------------------------------------------------------
# Lists


def _rows(queryset, shown: int = LISTED) -> Rows:
    """The first `shown` rows and how many there are in all, in one query (a window count over the whole set)."""
    rows = list(queryset.annotate(in_all=Over(Count('pk')))[:shown])
    return Rows(rows, rows[0].in_all if rows else 0)


def open_contact_messages(shown: int = LISTED) -> Rows | AllClear:
    """The messages still to handle (the inbox's default view, the sidebar's count): the new ones first, then those
    in progress, each the longest waiting first; none: that the inbox is clear (one query)."""
    waiting = (ContactMessage.objects.exclude(status__in=CLOSED_STATUSES)
               .annotate(first=Case(When(status=ContactStatus.NEW, then=Value(0)), default=Value(1)))
               .order_by('first', 'created_at'))
    rows = _rows(waiting, shown)
    return rows or AllClear(_('No messages waiting'), _('Every message has been handled.'))


def latest_reviews(shown: int = LISTED) -> Rows:
    return _rows(Reviews.objects.select_related('station', 'song__artist').order_by('-created_at'), shown)


@dataclass(frozen=True)
class Played:
    pk: int
    name: str
    artist: str
    plays: int
    stations: int


def top_songs(window: Window, shown: int = LISTED) -> list[Played]:
    """The songs most stations played in the window, then the most played (one query). Only songs with an artist:
    station names, jingles and news come without one, and one station looping an album would fill the list."""
    rows = (
        StationsNowPlayingHistory.objects
        .filter(timestamp__gte=window.start, timestamp__lt=window.end, song__artist__isnull=False)
        .values('song_id', 'song__name', 'song__artist__name')
        .annotate(stations=Count('station_id', distinct=True), plays=Count(_song_start(), distinct=True))
        .order_by('-stations', '-plays', 'song__name')[:shown]
    )
    return [
        Played(row['song_id'], row['song__name'], row['song__artist__name'], row['plays'], row['stations'])
        for row in rows
    ]


@dataclass(frozen=True)
class Audience:
    pk: int
    title: str
    thumbnail_url: str
    average: int  # both together
    servers: int | None  # the average its own servers reported (None: they reported no count)
    hls: int | None  # our HLS listeners on average (None: not recorded in the window)


def top_stations(window: Window, shown: int = LISTED) -> list[Audience]:
    """The stations with the most listeners on average in the window, their servers' counts (the average of their
    reports) and our HLS listeners (over the minutes recorded) together (one query)."""
    station = ('station_id', 'station__title', 'station__thumbnail_url')
    counts = (
        StationsNowPlayingHistory.objects
        .filter(timestamp__gte=window.start, timestamp__lt=window.end, listeners__isnull=False)
        .values(*station)
        .annotate(value=Avg('listeners'), minutes=Value(0), hls=Value(False))
        .order_by()
    )
    servers, hls, about, minutes = {}, {}, {}, 0
    for row in counts.union(hls_listeners.per_station(window.start, window.end, *station), all=True):
        if row['station_id'] is None:
            minutes = row['minutes']
            continue
        about[row['station_id']] = (row['station__title'], row['station__thumbnail_url'] or '')
        (hls if row['hls'] else servers)[row['station_id']] = row['value'] or 0
    found = []
    for pk, (title, thumbnail_url) in about.items():
        ours = hls.get(pk, 0) / minutes if minutes else None
        average = _added(servers.get(pk), ours)
        if average and round(average):
            found.append(Audience(pk, title, thumbnail_url, round(average), _rounded(servers.get(pk)), _rounded(ours)))
    found.sort(key=lambda audience: (-audience.average, audience.title))
    return found[:shown]


def _rounded(value: float | None) -> int | None:
    return round(value) if value is not None else None


# ---------------------------------------------------------------------------------------------------------------------
# Breakdowns


AGREEMENT_ORDER = (
    AgreementStatus.ACCEPTED, AgreementStatus.OPENED, AgreementStatus.SENT, AgreementStatus.NOT_SENT,
    AgreementStatus.DECLINED,
)


@dataclass(frozen=True)
class Agreements:
    by_status: list[tuple[str, str, int]]  # (status, label, count) in AGREEMENT_ORDER
    to_review: int

    @property
    def total(self) -> int:
        return sum(count for _status, _label, count in self.by_status)


def agreements() -> Agreements:
    """Agreements by status, and how many have changes to review (one query)."""
    counts = Agreement.objects.aggregate(
        to_review=Count('pk', filter=Q(to_review=True)),
        **{status.value: Count('pk', filter=Q(status=status)) for status in AGREEMENT_ORDER},
    )
    return Agreements([(s.value, s.label, counts[s.value]) for s in AGREEMENT_ORDER], counts['to_review'])


@dataclass(frozen=True)
class Platforms:
    by_platform: list[tuple[str, int]]  # (platform as the apps send it, devices), the most first

    @property
    def total(self) -> int:
        return sum(count for _platform, count in self.by_platform)


def app_devices(window: Window, shown: int = 4) -> Platforms:
    """Devices that opened an app since the window's start, by platform; the rest added up as "" (one query)."""
    rows = (
        AppUsers.objects.filter(device_last_seen_at__gte=window.start, device_last_seen_at__lt=window.end)
        .values(platform=Coalesce(Lower('device_platform'), Value(''))).annotate(n=Count('pk')).order_by('-n', 'platform')
    )
    counts = [(row['platform'], row['n']) for row in rows]
    rest = sum(n for _platform, n in counts[shown:])
    return Platforms(counts[:shown] + ([('', rest)] if rest else []))


# ---------------------------------------------------------------------------------------------------------------------
# Announcements


SHOWING, SCHEDULED, SENT, ENDED, DRAFT, PREVIEW = 'showing', 'scheduled', 'sent', 'ended', 'draft', 'preview'
LATEST_ANNOUNCEMENTS = 50  # read, at most, to choose the ones shown


@dataclass(frozen=True)
class AnnouncementLine:
    announcement: Announcement
    state: str  # SHOWING, SCHEDULED, SENT, ENDED, DRAFT or PREVIEW

    @property
    def open_rate(self) -> float | None:
        """The share of the phones its notification reached that opened it, in percent."""
        sent = self.announcement
        return sent.push_opens / sent.push_sent_count * 100 if sent.push_sent_count else None


def _state(announcement: Announcement, now: datetime) -> str:
    if announcement.status == AnnouncementStatus.DRAFT:
        return DRAFT
    if announcement.status == AnnouncementStatus.PREVIEW:
        return PREVIEW
    if announcement.starts_at > now:
        return SCHEDULED
    if announcement.ends_at is None or announcement.ends_at > now:
        return SHOWING
    return SENT if announcement.push_sent_at else ENDED


ORDER = (SHOWING, SCHEDULED, SENT, ENDED, PREVIEW, DRAFT)


def latest_announcements(now: datetime | None = None, shown: int = LISTED) -> Rows:
    """What the apps show now, then what is scheduled (the soonest first), then the latest notifications sent and the
    rest, the newest first: the announcements as they stand, never an empty card while there is one (one query)."""
    now = now or timezone.now()
    columns = ('pk', 'title', 'status', 'starts_at', 'ends_at', 'push_schedule', 'push_confirmed_at', 'push_sent_at',
               'push_sent_count', 'push_opens', 'updated_at')
    found = list(Announcement.objects.only(*columns).annotate(in_all=Over(Count('pk')))
                 .order_by('-updated_at')[:LATEST_ANNOUNCEMENTS])
    lines = [AnnouncementLine(announcement, _state(announcement, now)) for announcement in found]

    def order(line: AnnouncementLine):
        announcement = line.announcement
        if line.state == SCHEDULED:
            moment = announcement.starts_at.timestamp()
        else:  # the newest first
            moment = -(announcement.push_sent_at or announcement.starts_at or announcement.updated_at).timestamp()
        return ORDER.index(line.state), moment

    lines.sort(key=order)
    return Rows(lines[:shown], found[0].in_all if found else 0)
