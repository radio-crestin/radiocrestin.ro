"""A station owner's home in the admin (/portal/ for partners, views/home.py): admin_portal dashboard widgets, as the
staff Overview's (radio_crestin/overview_widgets.py), on the page PAGE: listeners now, the average, listening
hours, the peak and the songs played over the toolbar's dates (each against the period before), the busiest hours of
the day, the most played songs, the stream's uptime and its latest outages and, for an owner of several, each
station. Their numbers: services/stats.py and radio_crestin services/uptime.py.

Only station owners see them (403 for anyone else, staff included). The numbers are of all the owner's stations, or
of the one the page's URL names (`?station=<id>`, a parameter of the page's own: the toolbar keeps it, every fragment
gets it and its cache key counts it; another's station is a 404). Registered from apps.py's ready()."""
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.components.charts import BarChart, Format, LineChart, MeterChart, MetricCard, Series
from superapp.apps.admin_portal.ui.dashboard import register_dashboard_params, register_widget
from superapp.apps.admin_portal.ui.dashboard.periods import HOUR, MONTH

from superapp.apps.radio_crestin import uptime_card
from superapp.apps.radio_crestin.services import uptime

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


# What each widget says when it has nothing to show (a new station's first day, today before it is counted).
EMPTY_TEXTS = {
    'listening_now': _('No listeners reported in the last hour'),
    'average_listeners': _('No listener counts on these days yet'),
    'listening_hours': _('No listener counts on these days yet'),
    'peak_listeners': _('No listener counts on these days yet'),
    'songs_played': _('No songs counted on these days yet'),
    'busiest_hours': _('No listener counts on these days yet'),
    'top_songs': _('No songs counted on these days yet'),
    'stations': _('No enabled stations'),
    'uptime': uptime_card.EMPTY_TEXT,
    'outages': _('Your stations were not down on these dates'),
}
_specs: dict[str, tuple] = {}


def _add(slug, title, **options):
    _specs[slug] = (title, {'page': PAGE, 'permission': owner_only, 'per_user': True, 'timeout': PERIOD,
                            'default': True, 'empty_text': EMPTY_TEXTS[slug], **options})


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


def _register_metric(slug, title, kind, *, info, href=''):
    _add(
        slug, title, group=LISTENERS if kind != stats.PLAYS else MUSIC, kind='metric', span=2,
        compute=lambda q: stats.metric(_stations(q), q.window, kind),
        render=lambda data, q: _metric_card(data, q, title=title, info=info, href=reverse(href) if href else ''),
        empty=lambda data: data.value is None and data.previous is None, info=info, href=href,
    )


# ---------------------------------------------------------------------------------------------------------------------
# Now


NOW_INFO = _("Your stations' own servers' listener count from the last hour, plus those listening through Radio "
             "Creștin's stream: the number the apps show.")


def _now_card(now, query):
    segments = [(_("Your stations' servers"), now.reported or 0, 'chart-2'), (_("Radio Creștin's stream"), now.ours,
                                                                                 'chart-1')]
    meter = MeterChart(segments=segments, label=_('Listeners now by source'))
    return MetricCard(_('Listening now'), now.total, NUMBER, chart=meter, info=NOW_INFO, updated=query.updated)


def _register_now():
    _add(
        'listening_now', _('Listening now'), group=LISTENERS, kind='metric', span=2, filtered=False, timeout=NOW,
        compute=lambda q: stats.total_now(stats.listening_now(_stations(q))), render=_now_card,
        empty=lambda now: now.total is None, info=NOW_INFO,
    )


# ---------------------------------------------------------------------------------------------------------------------
# The period


DAYS_NOTE = _('A day is counted once it is over: today shows tomorrow.')


def _register_period():
    _register_metric(
        'average_listeners', _('Average listeners'), stats.AVERAGE,
        info=_("How many listened at once on average, from the listener count your stations' servers report at every "
               "change (a count stands until the next, 30 minutes at most); several stations add up. ") + DAYS_NOTE,
    )
    _register_metric(
        'listening_hours', _('Listening hours'), stats.HOURS,
        info=_('Listeners multiplied by the time they listened: 10 listeners for an hour are 10 hours. ') + DAYS_NOTE,
    )
    _register_metric(
        'peak_listeners', _('Peak listeners'), stats.PEAK,
        info=_('The most listeners one of your stations had at once. ') + DAYS_NOTE,
    )
    _register_metric(
        'songs_played', _('Songs played'), stats.PLAYS, href=SONGS,
        info=_('How many times a song we recognise started on your stations. ') + DAYS_NOTE,
    )


def _hours_chart(hours, query):
    categories = [f'{hour:02d}:00' for hour in range(len(hours))]
    return BarChart(categories=categories, series=[Series(str(_('Average listeners')), list(zip(categories, hours,
                                                                                            strict=True)))],
                    height=200, y_format=NUMBER, legend=False, label=_('Average listeners at each hour of the day'))


def _register_hours():
    _add(
        'busiest_hours', _('Busiest hours'), group=LISTENERS, kind='chart', span=3, placeholder='bar',
        compute=lambda q: stats.by_hour(_stations(q), q.window), render=_hours_chart,
        empty=lambda hours: not any(hours),
        info=_('Listeners on average at each hour of the day (Romania time) over the chosen dates. ') + DAYS_NOTE,
    )


# ---------------------------------------------------------------------------------------------------------------------
# Lists


def _register_lists():
    _add(
        'top_songs', _('Most played songs'), group=MUSIC, kind='list', span=3,
        compute=lambda q: stats.top_songs(_stations(q), q.window), template='partners/widgets/top_songs.html',
        href=_songs_url,
        info=_('The songs your stations played most over the chosen dates; jingles and shows, which come without an '
               'artist, are left out. ') + DAYS_NOTE,
    )
    _add(
        'stations', _('Your stations'), group=LISTENERS, kind='list', span=3, timeout=NOW,
        compute=lambda q: stats.per_station(stats.owned_stations(q.request), q.window),
        template='partners/widgets/stations.html', permission=several_stations,
        info=_('Each station: its listeners on average and at the peak over the chosen dates, now, and its uptime.'),
    )


# ---------------------------------------------------------------------------------------------------------------------
# The stream


UPTIME_INFO = _("The share of time your stations' streams were up, from our stream checks; the bars are the minutes "
                "down in each interval. Outages are recorded from the day this card was added.")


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
        info=_('When your stations were down over the chosen dates, the latest first, and for how long.'),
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
