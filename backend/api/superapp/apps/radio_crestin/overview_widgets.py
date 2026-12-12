"""The widgets of the admin's Overview (/portal/, views/overview.py): admin_portal dashboards (ui/dashboard/), each
computed with one aggregate query (services/overview.py) and drawn with the theme's charts or a list template
(templates/radio_crestin/overview/). Registered from apps.py's ready(). A new person sees DEFAULTS, in that order:
the stations and the inbox first, then listeners and music, then content; the rest waits in "+ Add"."""

from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.components.charts import Format, LineChart, MeterChart, MetricCard, Series
from superapp.apps.admin_portal.ui.dashboard import register_widget
from superapp.apps.admin_portal.ui.dashboard.periods import HOUR, MONTH

from .models.agreements import AgreementStatus
from . import listener_chart, uptime_card
from .services import overview, uptime
from .services.overview_cache import AGREEMENTS, ANNOUNCEMENTS, INBOX, REVIEWS, STATIONS, shaped, versioned

PAGE = 'home'
STATIONS_GROUP, LISTENERS, MUSIC, INBOX_GROUP, CONTENT, APPS = (
    _('Stations'), _('Listeners'), _('Music'), _('Partners and inbox'), _('Content'), _('Apps'),
)
# A new person's overview, in this order: thirds, halves, thirds, halves.
DEFAULTS = (
    'stations_live', 'listening_now', 'new_messages',
    'stations_attention', 'uptime', 'most_downtime', 'agreements',
    'reported_listeners', 'songs_played', 'top_songs',
    'announcements', 'latest_reviews',
)
NOW = 60  # seconds the numbers of now (uptime, listeners) are kept
PERIOD = 300  # seconds the numbers of a period are kept
CARD_CHART_HEIGHT = 160
NUMBER = Format.number()
COMPARE = 'chart-compare'
AGREEMENT_COLORS = {
    AgreementStatus.ACCEPTED: 'chart-5', AgreementStatus.OPENED: 'chart-2', AgreementStatus.SENT: 'chart-1',
    AgreementStatus.NOT_SENT: COMPARE, AgreementStatus.DECLINED: 'chart-4',
}
PLATFORM_NAMES = {'android': _('Android'), 'ios': _('iOS'), 'web': _('Website'), '': _('Other')}
# What each widget says when it has nothing to show, instead of "No data".
EMPTY_TEXTS = {
    'stations_live': _('No enabled stations'),
    'stations_attention': _('No station needs attention'),
    'stations_with_song_info': _('No songs reported in this period'),
    'reported_listeners': _('Listeners are kept for 7 days'),
    'top_stations': _('No listeners in this period'),
    'new_messages': _('No contact messages yet'),
    'agreements': _('No agreements yet'),
    'songs_played': _('No songs played in this period'),
    'top_songs': _('No songs played in this period'),
    'new_songs': _('No new songs in this period'),
    'announcements': _('No announcements yet'),
    'latest_reviews': _('No reviews yet'),
    'app_devices': _('No app opened in this period'),
    'uptime': uptime_card.EMPTY_TEXT,
    'most_downtime': _('No station has a stream check yet'),
}


_specs: dict[str, tuple] = {}


def _add(slug, title, **options):
    options['version'] = shaped(options.get('version'))
    _specs[slug] = (title, {'empty_text': EMPTY_TEXTS.get(slug, ''), **options})


def _x_format(interval):
    return {HOUR: 'time', MONTH: 'month'}.get(interval, 'date')


def _url(name, query=''):
    return reverse(f'admin:radio_crestin_{name}') + (f'?{query}' if query else '')


def _metric_card(metric, query, *, title, info, href):
    """A metric card: the period's value against the compared period, both as lines."""
    series = [Series(str(title), metric.points)]
    if metric.compare_points:
        series.append(Series(_('Previous period'), metric.compare_points, color=COMPARE, dashed=True))
    chart = LineChart(series=series, height=CARD_CHART_HEIGHT, x_format=_x_format(query.window.interval),
                      legend=False, y_axis='ends')
    return MetricCard(title, metric.value, NUMBER, previous=metric.previous, chart=chart, info=info, href=href,
                      updated=query.updated)


def _period_metric(slug, title, compute, *, group, info, permission, href, empty=lambda data: data.empty):
    _add(
        slug, title, group=group, kind='metric', span=2, timeout=PERIOD, compute=lambda q: compute(q.window, q.now),
        render=lambda data, q: _metric_card(data, q, title=title, info=info, href=_url(href)),
        empty=empty, info=info, permission=permission, href=f'admin:radio_crestin_{href}',
    )


# ---------------------------------------------------------------------------------------------------------------------
# Stations


def _stations_live_card(counts, query):
    meter = MeterChart(segments=[
        (_('Live'), counts.live, 'chart-5'), (_('Down'), counts.down, 'chart-4'),
        (_('Not reporting'), counts.not_reporting, 'chart-3'),
    ], label=_('Enabled stations by state'))
    return MetricCard(_('Stations live'), counts.live, NUMBER, chart=meter, info=STATIONS_LIVE_INFO,
                      href=_url('stations_changelist'), updated=query.updated)


STATIONS_LIVE_INFO = _('Enabled stations whose stream is up and reported in the last 10 minutes.')
UPTIME_INFO = _("Stream checks show the percentage of time all enabled stations were available, combined, and in "
                "each interval. Outages are recorded from the day we added this chart: the days before have no line.")


def _register_stations():
    _add(
        'stations_live', _('Stations live'), group=STATIONS_GROUP, kind='metric', span=2, filtered=False,
        timeout=NOW, version=versioned(STATIONS), compute=lambda q: overview.station_counts(q.now),
        render=_stations_live_card, empty=lambda data: data.empty, info=STATIONS_LIVE_INFO,
        permission='radio_crestin.view_stations', href='admin:radio_crestin_stations_changelist',
    )
    _add(
        'stations_attention', _('Stations needing attention'), group=STATIONS_GROUP, kind='list', span=3,
        filtered=False, timeout=NOW, version=versioned(STATIONS),
        compute=lambda q: overview.stations_needing_attention(q.now),
        template='radio_crestin/overview/station_issues.html', permission='radio_crestin.view_stations',
        info=_('Enabled stations that are down, sent no report for 10 minutes, or kept one song for 2 hours.'),
        href=lambda q: _url('stations_changelist', 'view=attention'),
    )
    _add(
        'uptime', _('Uptime'), group=STATIONS_GROUP, kind='metric', span=2, timeout=NOW,
        compute=lambda q: uptime.uptime(None, q.window, q.now),
        render=lambda data, q: uptime_card.uptime_card(data, q, title=_('Uptime'), info=UPTIME_INFO),
        empty=lambda data: data.empty, info=UPTIME_INFO, permission='radio_crestin.view_stationsuptime',
        href='admin:radio_crestin_stations_changelist',  # each station's state (the uptime list is gone)
    )
    _add(
        'most_downtime', _('Stations down the longest'), group=STATIONS_GROUP, kind='list', span=2, timeout=NOW,
        compute=lambda q: uptime.most_down(None, q.window, q.now),
        template='radio_crestin/overview/most_downtime.html', permission='radio_crestin.view_stationsuptime',
        info=_("Uptime for enabled stations with the most downtime during this period."),
        href=lambda q: _url('stations_changelist', 'view=down'),  # the longest down first
    )
    _add(
        'stations_with_song_info', _('Stations with song info'), group=STATIONS_GROUP, kind='chart', span=3,
        timeout=PERIOD, compute=lambda q: overview.stations_with_song_info(q.window, q.now),
        render=lambda data, q: LineChart(
            series=_series(_('Stations'), data), x_format=_x_format(q.window.interval),
            label=_('Stations that reported a song, per interval'),
        ),
        empty=lambda data: data.empty, permission='radio_crestin.view_stationsnowplayinghistory',
        info=_('Stations that reported a known song in each interval. A drop is a scraper or stream outage.'),
        href=lambda q: _url('stations_changelist', 'view=stale'),
    )


def _series(name, metric):
    series = [Series(str(name), metric.points)]
    if metric.compare_points:
        series.append(Series(_('Previous period'), metric.compare_points, color=COMPARE, dashed=True))
    return series


# ---------------------------------------------------------------------------------------------------------------------
# Listeners


LISTENING_NOW_INFO = _("The apps add live Radio Creștin listeners (HLS sessions) to the listener counts reported by "
                       "station servers in the last hour.")


def _listening_now_card(data, query):
    meter = MeterChart(segments=[
        (_('Radio Creștin streams'), data.ours, 'chart-1'), (_("Stations' own servers"), data.reported, 'chart-2'),
    ], label=_('Listeners now by source'))
    return MetricCard(_('Listening now'), data.total, NUMBER, chart=meter, info=LISTENING_NOW_INFO,
                      href=_url('listeningsessions_changelist'), updated=query.updated)


LISTENERS_INFO = _("In each interval: the listeners each station's servers reported (each station's average, added "
                   "up) and those listening through Radio Creștin (HLS), stacked. The total shown is the average "
                   "across intervals. Both are kept for 7 days; HLS listeners are recorded from the day we added "
                   "them: the days before have none.")


def _listeners_card(data, query):
    chart = listener_chart.split_chart(data, query.window.interval, height=CARD_CHART_HEIGHT,
                                       label=_('Average listeners in each interval, by source'))
    return MetricCard(_('Average listeners'), data.value, NUMBER, previous=data.previous, chart=chart,
                      info=LISTENERS_INFO, href=_url('stations_changelist'), updated=query.updated)


def _register_listeners():
    _add(
        'listening_now', _('Listening now'), group=LISTENERS, kind='metric', span=2, filtered=False, timeout=NOW,
        compute=lambda q: overview.listening_now(q.now), render=_listening_now_card, info=LISTENING_NOW_INFO,
        permission=('radio_crestin.view_listeningsessions', 'radio_crestin.view_stations'),
        href='admin:radio_crestin_listeningsessions_changelist',
    )
    # The slug of its first version (the servers' counts only), which people's arrangements keep.
    _add(
        'reported_listeners', _('Average listeners'), group=LISTENERS, kind='metric', span=2, timeout=PERIOD,
        compute=lambda q: overview.listeners(q.window, q.now), render=_listeners_card, info=LISTENERS_INFO,
        empty=lambda data: data.unknown,  # a quiet period draws its zeros; only one no longer kept has words
        permission='radio_crestin.view_stationsnowplayinghistory', href='admin:radio_crestin_stations_changelist',
    )
    _add(
        'top_stations', _('Top stations by listeners'), group=LISTENERS, kind='list', span=2, timeout=PERIOD,
        compute=lambda q: overview.top_stations(q.window), template='radio_crestin/overview/top_stations.html',
        permission=('radio_crestin.view_stationsnowplayinghistory', 'radio_crestin.view_stations'),
        info=_("Average listeners in the period: those the stations' own servers reported and those listening "
               "through Radio Creștin (HLS), together."),
        href='admin:radio_crestin_stations_changelist',
    )


# ---------------------------------------------------------------------------------------------------------------------
# Music


def _songs_url(query):
    window = query.window
    return _url('songs_changelist', f'created_at__gte={window.start:%Y-%m-%d}&created_at__lt={window.end:%Y-%m-%d}')


def _register_music():
    _period_metric(
        'songs_played', _('Songs played'), overview.songs_played, group=MUSIC,
        info=_('Songs the stations started, counted once per station. Song history is kept for 7 days.'),
        permission='radio_crestin.view_stationsnowplayinghistory', href='songs_changelist',
    )
    _add(
        'top_songs', _('Top songs'), group=MUSIC, kind='list', span=2, timeout=PERIOD,
        compute=lambda q: overview.top_songs(q.window), template='radio_crestin/overview/top_songs.html',
        permission=('radio_crestin.view_stationsnowplayinghistory', 'radio_crestin.view_songs'),
        info=_("Songs ranked by the number of stations that played them, then by total plays. Entries without an "
               "artist, such as jingles and news, are excluded."),
        href='admin:radio_crestin_songs_changelist',
    )
    info = _("Songs first played during this period. We add each song to the catalogue the first time a station "
             "plays it.")
    _add(
        'new_songs', _('New songs'), group=MUSIC, kind='metric', span=2, timeout=PERIOD,
        compute=lambda q: overview.new_songs(q.window),
        render=lambda data, q: _metric_card(data, q, title=_('New songs'), info=info, href=_songs_url(q)),
        empty=lambda data: data.empty, info=info, permission='radio_crestin.view_songs', href=_songs_url,
    )


# ---------------------------------------------------------------------------------------------------------------------
# Partners and inbox


def _agreements_chart(data, query):
    return MeterChart(
        segments=[(label, count, AGREEMENT_COLORS[status]) for status, label, count in data.by_status],
        rows=True, label=_('Agreements by status'),
    )


def _register_inbox():
    _add(  # the slug of its first version (new messages only), which people's arrangements keep
        'new_messages', _('Open messages'), group=INBOX_GROUP, kind='list', span=2, filtered=False,
        timeout=NOW, version=versioned(INBOX), compute=lambda q: overview.open_contact_messages(),
        template='radio_crestin/overview/contact_messages.html', permission='radio_crestin.view_contactmessage',
        info=_('Messages still to handle, as the inbox shows them: the new ones first, then those in progress, '
               'each the longest waiting first.'),
        href='admin:radio_crestin_contactmessage_changelist',  # its default view: the open ones
    )
    _add(
        'agreements', _('Agreements'), group=INBOX_GROUP, kind='chart', span=3, filtered=False, timeout=PERIOD,
        placeholder='meter', version=versioned(AGREEMENTS), compute=lambda q: overview.agreements(), render=_agreements_chart,
        template='radio_crestin/overview/agreements.html', empty=lambda data: not data.total,
        permission='radio_crestin.view_agreement', info=_('Agreements with station owners and music producers.'),
        href='admin:radio_crestin_agreement_changelist',
    )


# ---------------------------------------------------------------------------------------------------------------------
# Content and apps


def _devices_chart(data, query):
    return MeterChart(
        segments=[(PLATFORM_NAMES.get(platform, platform), count) for platform, count in data.by_platform],
        rows=True, label=_('App devices by platform'),
    )


def _register_content():
    _add(
        'announcements', _('Announcements'), group=CONTENT, kind='list', span=3, filtered=False, timeout=NOW,
        version=versioned(ANNOUNCEMENTS), compute=lambda q: overview.latest_announcements(q.now),
        template='radio_crestin/overview/announcements.html', permission='radio_crestin.view_announcement',
        info=_('What the apps show now, what is scheduled, then the latest notifications sent (with how many opened '
               'them) and the other announcements.'),
        href='admin:radio_crestin_announcement_changelist',
    )
    _add(
        'latest_reviews', _('Latest reviews'), group=CONTENT, kind='list', span=3, filtered=False, timeout=NOW,
        version=versioned(REVIEWS), compute=lambda q: overview.latest_reviews(),
        template='radio_crestin/overview/reviews.html', permission='radio_crestin.view_reviews',
        href='admin:radio_crestin_reviews_changelist',
    )
    _add(
        'app_devices', _('App devices'), group=APPS, kind='chart', span=2, timeout=PERIOD, placeholder='meter',
        compute=lambda q: overview.app_devices(q.window), render=_devices_chart, empty=lambda data: not data.total,
        permission='radio_crestin.view_appusers',
        info=_('Devices that opened the app in the period, by platform. A device is forgotten 7 days after it '
               'registered and registers again when the app opens.'),
        href=lambda q: _url('appusers_changelist', f'device_last_seen_at__gte={q.window.start:%Y-%m-%d}'),
    )


def register():
    """Every widget, the defaults first in their order (a new person's overview and the catalogue follow it)."""
    _register_stations()
    _register_listeners()
    _register_inbox()
    _register_music()
    _register_content()
    first = [slug for slug in DEFAULTS if slug in _specs]
    for slug in first + [slug for slug in _specs if slug not in DEFAULTS]:
        title, options = _specs[slug]
        register_widget(slug, title, page=PAGE, default=slug in DEFAULTS, **options)
