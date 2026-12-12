"""One station's numbers at the top of its page in a station owner's admin (admin/partner_stations.py; the fragment:
views/station_stats.py): listeners now, the average listeners and listening hours over the last 7 or 30 days against
the days before, the uptime and the last outage, the rating and the reviews not opened yet, the average listeners per
day and at each hour of the day (its server's and Radio Creștin's HLS listeners, stacked), and the most played songs. The same numbers as the home's (services/stats.py,
radio_crestin services/uptime.py), from the daily roll-ups and the latest reports, kept as long as those keep them;
aggregates only."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db.models import Avg, Count
from django.utils import timezone

from superapp.apps.admin_portal.ui.dashboard import Rows
from superapp.apps.admin_portal.ui.dashboard.periods import DAY, PREVIOUS_PERIOD, Window, window_between
from superapp.apps.radio_crestin.models import Reviews, StationOutage
from superapp.apps.radio_crestin.services import uptime
from superapp.apps.radio_crestin.services.overview import Metric

from . import reviews, stats

PERIODS = (7, 30)  # days, the period switch's choices
SONGS_SHOWN = 4


@dataclass(frozen=True)
class Rating:
    average: float | None
    count: int  # public reviews (star-only ones too)
    unopened: int  # with a message the owner hasn't opened yet


@dataclass(frozen=True)
class Summary:
    days: int
    window: Window
    now: stats.Now
    average: Metric
    hours: Metric
    reported: bool  # listeners were counted on one of these days, by its server or our HLS recording (else its
    # listener numbers say so)
    by_hour: stats.ByHour  # listeners on average at each hour of the day, 0-23 (Bucharest), apart and together
    uptime: uptime.Uptime
    last_outage: StationOutage | None
    rating: Rating
    songs: Rows


def period_days(value) -> int:
    """A period switch's value as days: one of PERIODS, else the first."""
    return int(value) if str(value) in {str(days) for days in PERIODS} else PERIODS[0]


def window(days: int, now: datetime | None = None) -> Window:
    """The last `days` days, today included (a gap until it is counted), against the `days` before: the home's
    "Last 7 days"."""
    today = timezone.localdate(now or timezone.now())
    return window_between(today - timedelta(days=days - 1), today, DAY, PREVIOUS_PERIOD, now=now)


def summary(station, days: int, now: datetime | None = None) -> Summary:
    now = now or timezone.now()
    period = window(days, now)
    shown = [station]
    return Summary(
        days=days, window=period,
        now=stats.total_now(stats.listening_now(shown)),
        average=stats.metric(shown, period, stats.AVERAGE),
        hours=stats.metric(shown, period, stats.HOURS),
        reported=stats.counted(shown, period),
        by_hour=stats.split_by_hour(shown, period),
        uptime=uptime.uptime([station.pk], period, now),
        last_outage=StationOutage.objects.filter(station=station).order_by('-started_at').first(),
        rating=rating(station),
        songs=stats.top_songs(shown, period, shown=SONGS_SHOWN),
    )


def rating(station) -> Rating:
    """The station's public reviews: the average, how many, and the unopened ones (one query)."""
    found = Reviews.objects.filter(station=station, verified=True).aggregate(
        average=Avg('stars'), count=Count('pk'), unopened=Count('pk', filter=reviews.UNOPENED),
    )
    return Rating(found['average'], found['count'], found['unopened'])
