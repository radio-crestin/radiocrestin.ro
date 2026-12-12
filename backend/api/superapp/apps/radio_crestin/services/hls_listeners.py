"""Radio Creștin's own listeners over time: those listening through our HLS streams, recorded each minute
(HlsListenerMinute) so the Overview and the station owners' statistics show them beside the counts the stations'
servers report. The design (what is recorded, kept and rolled up, and how the numbers read it): services/
listening_days.py's docstring, "Radio Creștin's own listeners (HLS)".

ListeningSessions holds only live sessions (tasks/delete_stale_listening_sessions.py removes the rest each minute), so
it can't say how many listened yesterday: `record` keeps each minute's count, from one aggregate query, in one insert.
"""
from __future__ import annotations

from datetime import datetime

from django.db.models import Avg, BooleanField, Count, IntegerField, Q, Sum, Value
from django.db.models.functions import Trunc
from django.utils import timezone

from ..models import HlsListenerMinute, ListeningSessions, Stations
from . import overview

SAMPLE_SECONDS = 60  # each minute's count stands for its minute
TOTAL = Q(station__isnull=True)


def minute_of(moment: datetime) -> datetime:
    return moment.replace(second=0, microsecond=0)


def live_by_station(now: datetime) -> dict[int, int]:
    """Each station's HLS sessions active in the last minute (the apps' "listeners" add the same), one query."""
    rows = (ListeningSessions.objects.filter(is_active=True, last_activity__gte=now - overview.LIVE_SESSION)
            .order_by().values('station_id').annotate(n=Count('pk')).values_list('station_id', 'n'))
    return dict(rows)


def record(now: datetime | None = None) -> int | None:
    """This minute's listeners: a row per station with any, and the total (also 0: it says the minute was recorded),
    in one insert. A minute already recorded (a second run) is left as it is: returns None; else the total."""
    now = now or timezone.now()
    minute = minute_of(now)
    if HlsListenerMinute.objects.filter(TOTAL, minute=minute).exists():
        return None
    counts = live_by_station(now)
    rows = [HlsListenerMinute(minute=minute, station_id=station_id, listeners=n) for station_id, n in counts.items()]
    total = sum(counts.values())
    rows.append(HlsListenerMinute(minute=minute, station=None, listeners=total))
    HlsListenerMinute.objects.bulk_create(rows, ignore_conflicts=True)
    return total


def forget_old(now: datetime | None = None) -> int:
    """Drops the minutes older than the now-playing history keeps (NOW_PLAYING_HISTORY_RETENTION_DAYS): the hourly
    roll-up has folded them into the listening days by then."""
    deleted, _kinds = HlsListenerMinute.objects.filter(minute__lt=overview.history_kept_since(now)).delete()
    return deleted


def total_by_bucket(window):
    """The HLS listeners on average in each bucket of the window and of the period it is compared with, as rows
    (bucket, station_id None, value) to be joined to the stations' own counts in one query (services/overview.py
    listeners). A bucket without a recorded minute has no row: a gap."""
    return (
        HlsListenerMinute.objects.filter(TOTAL, window.created_q('minute'))
        .annotate(bucket=Trunc('minute', window.interval))
        .values('bucket')
        .annotate(station_id=Value(None, output_field=IntegerField()), value=Avg('listeners'))
        .order_by()
    )


def per_station(start: datetime, end: datetime, *fields: str):
    """[start, end)'s HLS listeners by station, as rows (`fields`, the station's first; listener-minutes, minutes,
    True) to join to the stations' own counts in one query (services/overview.py top_stations). The row without a
    station is the total's: its minutes are the minutes recorded."""
    return (
        HlsListenerMinute.objects.filter(minute__gte=start, minute__lt=end)
        .values(*(fields or ('station_id',)))
        .annotate(value=Sum('listeners'), minutes=Count('pk'), hls=Value(True, output_field=BooleanField()))
        .order_by()
    )


def minutes_of_day(start: datetime, end: datetime) -> list[tuple[datetime, int | None, int]]:
    """Every row of [start, end): (minute, station_id or None for the total, listeners), the minute order; only the
    stations that still exist (one query)."""
    return list(
        HlsListenerMinute.objects.filter(minute__gte=start, minute__lt=end)
        .filter(Q(station__isnull=True) | Q(station__in=Stations.objects.all()))
        .order_by('minute').values_list('minute', 'station_id', 'listeners')
    )


__all__ = ['SAMPLE_SECONDS', 'forget_old', 'minute_of', 'minutes_of_day', 'per_station', 'record', 'total_by_bucket']
