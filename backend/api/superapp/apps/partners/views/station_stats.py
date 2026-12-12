"""The numbers in the right column of a station owner's station page (admin/partner_stations.py): a card that loads
after the page (`station_stats_lazy.html`, a skeleton of its size meanwhile) from `<id>/stats/?days=7|30`. Its head
has "View all" (the home, this station, these dates), then the period switch and five numbers, one a row, the most
important first (listeners now; average listeners and listening hours against the days before; uptime and the last
outage; the rating and the reviews not opened yet), each a link to where it comes from; then the average listeners
per day, the one chart, and the most played songs. Numbers: services/station_summary.py."""
from django.shortcuts import render
from django.urls import reverse
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _, ngettext

from superapp.apps.admin_portal.components.charts import ChartPlaceholder, Format, LineChart, Series
from superapp.apps.admin_portal.components.charts.metric_card import change, delta_text, delta_tone, from_nothing
from superapp.apps.admin_portal.templatetags.ui import icon, pill
from superapp.apps.admin_portal.ui.pages import Stat
from superapp.apps.admin_portal.ui.table import short_date
from superapp.apps.radio_crestin.services import uptime as uptime_service

from ..dashboard_widgets import EMPTY_TEXTS, NOT_REPORTING
from ..services import station_summary, stats

TEMPLATE = 'partners/admin/station_stats.html'
NUMBER = Format.number()
PERCENT = Format.percent(decimals=2)
RATING = Format.number(decimals=1)
COMPARE = 'chart-compare'
CHART_HEIGHT = 140  # the right column's
PERIOD_LABELS = {7: _('7 days'), 30: _('30 days')}


def stats_url(station_id, days=None) -> str:
    url = reverse('admin:partners_partnerstation_stats', args=(station_id,))
    return f'{url}?{urlencode({"days": days})}' if days else url


def page_url(station_id, days) -> str:
    """The station's page with this period (its lazy card loads it)."""
    return f"{reverse('admin:partners_partnerstation_change', args=(station_id,))}?{urlencode({'days': days})}"


def station_stats(request, station, days):
    found = station_summary.summary(station, days)
    home = home_url(station, found.window)
    return render(request, TEMPLATE, {
        'station': station, 'summary': found, 'home_url': home,
        'periods': [{'days': choice, 'label': PERIOD_LABELS[choice], 'url': stats_url(station.pk, choice),
                     'page': page_url(station.pk, choice), 'current': choice == days}
                    for choice in station_summary.PERIODS],
        'numbers': numbers(station, found, home),
        'chart': listeners_chart(found) if found.reported else None,
        'chart_empty': NOT_REPORTING if found.average.value is not None else EMPTY_TEXTS['average_listeners'],
        'songs_empty': EMPTY_TEXTS['top_songs'],
        'placeholder': ChartPlaceholder('line'),
        'songs_url': f"{reverse('admin:partners_partnersong_changelist')}?{urlencode({'station': station.pk, 'period': days})}",
    })


def home_url(station, window) -> str:
    """The home's dashboard for this station and these dates (services/stats.py STATION)."""
    first, last = stats.day_range(window.start, window.end)
    params = {'start': first.isoformat(), 'end': last.isoformat(), stats.STATION: station.pk}
    return f"{reverse('admin:index')}?{urlencode(params)}"


def numbers(station, found, home) -> list[Stat]:
    reviews = f"{reverse('admin:partners_partnerreview_changelist')}?{urlencode({'station': station.pk})}"
    return [
        Stat(_('Listening now'), NUMBER(found.now.total or 0), context=now_words(found.now), href=home),
        listeners(_('Average listeners'), found.average, found.reported, home),
        listeners(_('Listening hours'), found.hours, found.reported, home),
        Stat(_('Uptime'), PERCENT(found.uptime.value) if found.uptime.value is not None else '—',
             context=outage_words(found.last_outage), href=home),
        Stat(_('Rating'), rating_value(found.rating), context=rating_words(found.rating), href=reviews),
    ]


def listeners(label, metric, reported, home) -> Stat:
    """A listener number; "—" and why when the station's server sent no count on these days (not 0: nobody may
    have listened, or the server doesn't say)."""
    if metric.value is not None and not reported:
        return Stat(label, '—', context=NOT_REPORTING, href=home)
    return Stat(label, number(metric.value), context=compared(metric), href=home)


def number(value) -> str:
    return NUMBER(value) if value is not None else '—'


def now_words(now) -> str:
    if now.reported is None:
        return _('No count from your server in the last hour')
    if now.ours:
        return _('%(count)s through Radio Creștin') % {'count': NUMBER(now.ours)}
    return ''


def compared(metric):
    """"+4.2 % · 554 previous period": the change as a badge (none without a previous value), then the value."""
    if metric.value is None or metric.previous is None:
        return ''
    delta = change(metric.value, metric.previous)
    infinite = from_nothing(metric.value, metric.previous) if delta is None else None
    badge = ''
    if delta is not None:
        badge = pill(delta_tone(delta), delta_text(delta))
    elif infinite is not None:
        badge = pill('ok' if infinite > 0 else 'bad', '+∞' if infinite > 0 else '−∞')
    words = _('%(value)s previous period') % {'value': NUMBER(metric.previous)}
    return format_html('{} {}', badge, words) if badge else words


def outage_words(outage):
    if outage is None:
        return _('No outage recorded')
    when = short_date(outage.started_at)
    if outage.ended_at is None:
        return format_html('{} {}', pill('bad', _('Down now')), format_html(_('since {}'), when))
    lasted = uptime_service.duration((outage.ended_at - outage.started_at).total_seconds())
    return format_html(_('Last outage: {} · {}'), when, lasted)


def rating_value(rating):
    if not rating.count or rating.average is None:
        return '—'
    return format_html('{} {}', icon('star', size=18), RATING(rating.average))


def rating_words(rating):
    if not rating.count:
        return _('No reviews yet')
    count = ngettext('%(count)d review', '%(count)d reviews', rating.count) % {'count': rating.count}
    if not rating.unopened:
        return count
    unopened = ngettext('%(count)d unopened', '%(count)d unopened', rating.unopened) % {'count': rating.unopened}
    return format_html('{} · {}', count, pill('brand', unopened))


def listeners_chart(found) -> LineChart:
    """Average listeners each day, the days before dashed."""
    series = [Series(str(_('Average listeners')), found.average.points)]
    if found.average.compare_points:
        series.append(Series(str(_('Previous period')), found.average.compare_points, color=COMPARE, dashed=True))
    return LineChart(series=series, height=CHART_HEIGHT, x_format='date', y_format=NUMBER, legend=False,
                     y_axis='ends', label=_('Average listeners each day'))
