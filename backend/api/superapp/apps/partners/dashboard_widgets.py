"""A station owner's home in the admin (/portal/ for partners, views/home.py): admin_portal dashboard widgets, as the
staff Overview's (radio_crestin/overview_widgets.py), on the page PAGE: listeners now, the average, listening
hours, the peak and the songs played over the toolbar's dates (each against the period before), the busiest hours of
the day, the most played songs, the stream's uptime and its latest outages and, for an owner of several, each
station. Their numbers: services/stats.py and radio_crestin services/uptime.py.

Only station owners see them (403 for anyone else, staff included). The numbers are of all the owner's stations, or
of the one the page's URL names (`?station=<id>`, a parameter of the page's own: the toolbar keeps it, every fragment
gets it and its cache key counts it; another's station is a 404). Registered from apps.py's ready()."""
from dataclasses import dataclass
from typing import Any

from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.components.charts import BarChart, Format, LineChart, MeterChart, MetricCard, Series
from superapp.apps.admin_portal.ui.dashboard import register_dashboard_params, register_widget
from superapp.apps.admin_portal.ui.dashboard.periods import HOUR, MONTH

from superapp.apps.radio_crestin import listener_chart, uptime_card
from superapp.apps.radio_crestin.services import uptime
from superapp.apps.radio_crestin.services.overview_cache import shaped

from . import access
from .services import stats

PAGE = 'partner'
LISTENERS, MUSIC, STREAM = _('Listeners'), _('Music'), _('Stream')
DEFAULTS = (
    'listening_now', 'average_listeners', 'listening_hours',
    'busiest_hours', 'top_songs',
    'peak_listeners', 'songs_played', 'uptime',
    'stations', 'outages',
)
NUMBER = Format.number()
COMPARE = 'chart-compare'
CARD_CHART_HEIGHT = 160
NOW = 60  # seconds the numbers of now (listeners, uptime) are kept
PERIOD = 300  # seconds the numbers of a period are kept
SONGS = 'admin:partners_partnersong_changelist'


# What each widget says when it has nothing to show (today alone, before it is counted; no roll-ups yet). The
# listener charts have no words for a quiet station: they draw its zeros (listeners now always do).
EMPTY_TEXTS = {
    'average_listeners': _("No listener data yet for this period"),
    'listening_hours': _("No listener data yet for this period"),
    'peak_listeners': _("No listener data yet for this period"),
    'songs_played': _("No song data yet for this period"),
    'busiest_hours': _("No listener data yet for this period"),
    'top_songs': _("No song data yet for this period"),
    'stations': _('No enabled stations'),
    'uptime': uptime_card.EMPTY_TEXT,
    'outages': _("No stream checks for these stations yet"),
}
# A listener card of stations whose servers send no listener count says so, instead of 0 (t3: a 0 reads as "nobody
# listens"); a day with counts and nobody listening stays 0.
NOT_REPORTING = _("The station doesn't report its listener count")
NOT_REPORTING_SEVERAL = _("Your stations don't report their listener counts")
_specs: dict[str, tuple] = {}


@dataclass(frozen=True)
class Counted:
    """A listener widget's numbers (a Metric, the hours of the day), whether listeners were counted on those days
    (by its stations' servers, or by our HLS recording), and whether the roll-ups hold one of the days."""

    numbers: Any
    counted: bool
    stations: int
    filled: bool


def _counted(query, numbers) -> Counted:
    stations = _stations(query)
    return Counted(numbers, stats.counted(stations, query.window), len(stations), stats.holds_days(query.window))


def _silent_or(not_yet):
    """The empty words of a listener widget: "not counted yet" while no day is, else "not reported"."""
    def words(data: Counted):
        if not data.counted and data.filled:
            return NOT_REPORTING if data.stations == 1 else NOT_REPORTING_SEVERAL
        return not_yet
    return words


def _has_days(numbers) -> bool:
    """A Metric with a value, or hours of the day with numbers: some day of the window is counted."""
    if isinstance(numbers, stats.ByHour):
        return any(hour is not None for hour in numbers.total)
    return numbers.value is not None


def _add(slug, title, **options):
    options['version'] = shaped(options.get('version'))
    _specs[slug] = (title, {'page': PAGE, 'permission': owner_only, 'per_user': True, 'timeout': PERIOD,
                            'default': True, 'empty_text': EMPTY_TEXTS.get(slug, ''), **options})


def _songs_url(query):
    """"Songs" for about the dashboard's dates: the last 7 days, or 30 for longer."""
    first, last = stats.day_range(query.window.start, query.window.end)
    return reverse(SONGS) + ('?period=7' if (last - first).days < 7 else '')


def owner_only(request):
    return access.is_station_owner(request)


def several_stations(request):
    return owner_only(request) and len(stats.owned_stations(request)) > 1


def _stations(query):
    return stats.shown_stations(query.request)


def _station_ids(query):
    return [station.pk for station in _stations(query)]


def _x_format(interval):
    return {HOUR: 'time', MONTH: 'month'}.get(interval, 'date')


def _metric_card(metric, query, *, title, info, href=''):
    series = [Series(str(title), metric.points)]
    if metric.compare_points:
        series.append(Series(_('Previous period'), metric.compare_points, color=COMPARE, dashed=True))
    chart = LineChart(series=series, height=CARD_CHART_HEIGHT, x_format=_x_format(query.window.interval),
                      legend=False, y_axis='ends')
    return MetricCard(title, metric.value, NUMBER, previous=metric.previous, chart=chart, info=info, href=href,
                      updated=query.updated)


SERVERS = _("Your stations' servers")


def _listeners_card(metric, query, *, title, info, kind):
    """A listener card: the total, its servers' and our HLS listeners apart in each interval, stacked (a peak's two
    as lines: peaks don't add up)."""
    if kind == stats.PEAK:
        series = listener_chart.split_series(metric.servers, metric.hls, servers_name=SERVERS)
        chart = LineChart(series=series, height=CARD_CHART_HEIGHT, x_format=_x_format(query.window.interval),
                          legend=True, y_axis='ends', label=_('The most listeners at once in each interval, by source'))
    else:
        chart = listener_chart.split_chart(metric, query.window.interval, height=CARD_CHART_HEIGHT,
                                           servers_name=SERVERS, label=_('%(title)s in each interval, by source') % {
                                               'title': title})
    return MetricCard(title, metric.value, NUMBER, previous=metric.previous, chart=chart, info=info,
                      updated=query.updated)


def _register_metric(slug, title, kind, *, info, href=''):
    def card(metric, q):
        if kind in stats.LISTENER_KINDS:
            return _listeners_card(metric, q, title=title, info=info, kind=kind)
        return _metric_card(metric, q, title=title, info=info, href=reverse(href) if href else '')

    if kind == stats.PLAYS:
        _add(slug, title, group=MUSIC, kind='metric', span=2, compute=lambda q: stats.metric(_stations(q), q.window,
             kind), render=card, empty=lambda data: data.value is None, info=info, href=href)
        return
    _add(
        slug, title, group=LISTENERS, kind='metric', span=2,
        compute=lambda q: _counted(q, stats.metric(_stations(q), q.window, kind)),
        render=lambda data, q: card(data.numbers, q),
        empty=lambda data: not (data.counted and _has_days(data.numbers)),
        empty_text=_silent_or(EMPTY_TEXTS[slug]), info=info, href=href,
    )


# ---------------------------------------------------------------------------------------------------------------------
# Now


NOW_INFO = _("The apps show the total number of listeners reported by your stations in the last hour plus those "
             "listening through Radio Creștin.")


def _now_card(now, query):
    segments = [(_("Your stations' servers"), now.reported or 0, 'chart-2'), (_("Radio Creștin's stream"), now.ours,
                                                                                 'chart-1')]
    meter = MeterChart(segments=segments, label=_('Listeners now by source'))
    return MetricCard(_('Listening now'), now.total or 0, NUMBER, chart=meter, info=NOW_INFO, updated=query.updated)


def _register_now():
    _add(
        'listening_now', _('Listening now'), group=LISTENERS, kind='metric', span=2, filtered=False, timeout=NOW,
        compute=lambda q: stats.total_now(stats.listening_now(_stations(q))), render=_now_card, info=NOW_INFO,
    )


# ---------------------------------------------------------------------------------------------------------------------
# The period


DAYS_NOTE = _("Today's figures will be available tomorrow.")


def _register_period():
    _register_metric(
        'average_listeners', _('Average listeners'), stats.AVERAGE,
        info=_("The average number of people listening at the same time across all your stations: those your "
               "stations' servers report (we use each count until the next update, for up to 30 minutes) and those "
               "listening through Radio Creștin (HLS), apart and together. ") + DAYS_NOTE,
    )
    _register_metric(
        'listening_hours', _('Listening hours'), stats.HOURS,
        info=_("We add up the time each person listens, through your stations' servers and through Radio Creștin "
               "(HLS). For example, 10 people listening for one hour each count as 10 listening hours. ") + DAYS_NOTE,
    )
    _register_metric(
        'peak_listeners', _('Peak listeners'), stats.PEAK,
        info=_("The highest number of people listening to a single station at the same time, through its servers "
               "and through Radio Creștin (HLS) together; the lines show each apart. ") + DAYS_NOTE,
    )
    _register_metric(
        'songs_played', _('Songs played'), stats.PLAYS, href=SONGS,
        info=_("We count each song your stations started, also those we couldn't name. ") + DAYS_NOTE,
    )


def hours_series(by_hour: stats.ByHour):
    """The hours of the day as a stacked chart's categories, and its two series (servers, HLS)."""
    categories = [f'{hour:02d}:00' for hour in range(len(by_hour.total))]
    return categories, listener_chart.split_series(list(zip(categories, by_hour.servers, strict=True)),
                                                   list(zip(categories, by_hour.hls, strict=True)),
                                                   servers_name=SERVERS)


def _hours_chart(by_hour, query):
    categories, series = hours_series(by_hour)
    return BarChart(categories=categories, series=series, height=200, y_format=NUMBER, legend=True,
                    label=_('Average listeners at each hour of the day, by source'))


def _register_hours():
    _add(
        'busiest_hours', _('Busiest hours'), group=LISTENERS, kind='chart', span=3, placeholder='bar',
        compute=lambda q: _counted(q, stats.split_by_hour(_stations(q), q.window)),
        render=lambda data, q: _hours_chart(data.numbers, q),
        empty=lambda data: not (data.counted and _has_days(data.numbers)),
        empty_text=_silent_or(EMPTY_TEXTS['busiest_hours']),
        info=_('Listeners on average at each hour of the day (Romania time) over the chosen dates: through your '
               "stations' servers and through Radio Creștin (HLS), stacked. ") + DAYS_NOTE,
    )


# ---------------------------------------------------------------------------------------------------------------------
# Lists


def _register_lists():
    _add(
        'top_songs', _('Most played songs'), group=MUSIC, kind='list', span=3,
        compute=lambda q: stats.top_songs(_stations(q), q.window), template='partners/widgets/top_songs.html',
        href=_songs_url,
        info=_("The songs your stations played most often during this period. We exclude jingles and shows with no "
               "artist listed. ") + DAYS_NOTE,
    )
    _add(
        'stations', _('Your stations'), group=LISTENERS, kind='list', span=3, timeout=NOW,
        compute=lambda q: stats.per_station(stats.owned_stations(q.request), q.window),
        template='partners/widgets/stations.html', permission=several_stations,
        info=_("See the current, average and peak listener counts for each station, along with its uptime for the "
               "selected period."),
    )


# ---------------------------------------------------------------------------------------------------------------------
# The stream


UPTIME_INFO = _("Our checks show what percentage of the time your stations were on air, in all and in each "
                "interval. Outages are recorded from the day we added this chart: the days before have no line.")


def _register_stream():
    _add(
        'uptime', _('Uptime'), group=STREAM, kind='metric', span=2, timeout=NOW,
        compute=lambda q: uptime.uptime(_station_ids(q), q.window, q.now),
        render=lambda data, q: uptime_card.uptime_card(data, q, title=_('Uptime'), info=UPTIME_INFO),
        empty=lambda data: data.empty, info=UPTIME_INFO,
    )
    _add(
        'outages', _('Latest outages'), group=STREAM, kind='list', span=3, timeout=NOW,
        compute=lambda q: uptime.latest_outages(_station_ids(q), q.window, q.now),
        template='partners/widgets/outages.html',
        info=_("See when each outage started and how long it lasted, starting with the most recent."),
    )


def register():
    """Every widget of the partner's home, in DEFAULTS' order (a new partner's home and the catalogue follow it)."""
    _register_now()
    _register_period()
    _register_hours()
    _register_lists()
    _register_stream()
    register_dashboard_params(PAGE, stats.STATION)
    for slug in sorted(_specs, key=lambda slug: DEFAULTS.index(slug) if slug in DEFAULTS else len(DEFAULTS)):
        title, options = _specs[slug]
        register_widget(slug, title, **options)
