"""The numbers in the right column of a station owner's station page (admin/partner_stations.py): a card that loads
after the page (`station_stats_lazy.html`, a skeleton of its size meanwhile) from `<id>/stats/?days=7|30`: the
period switch and five numbers, one a row, the most important first (listeners now; average listeners and listening
hours against the days before; uptime and the last outage; the rating and the reviews not opened yet), each a link
to where it comes from; then two compact bar charts, the home's "Busiest hours" kind: the average listeners each day
and at each hour of the day (with the busiest stretch in words); then the most played songs, and "All statistics":
the home for this station and these dates. Numbers: services/station_summary.py."""
from django.shortcuts import render
from django.urls import reverse
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _, ngettext

from superapp.apps.admin_portal.components.charts import BarChart, ChartPlaceholder, Format
from superapp.apps.admin_portal.components.charts.metric_card import change, delta_text, delta_tone, from_nothing
from superapp.apps.admin_portal.templatetags.ui import icon, pill
from superapp.apps.admin_portal.ui.pages import Stat
from superapp.apps.admin_portal.ui.table import short_date
from superapp.apps.radio_crestin import listener_chart
from superapp.apps.radio_crestin.services import uptime as uptime_service

from ..dashboard_widgets import EMPTY_TEXTS, NOT_REPORTING
from ..services import station_summary, stats

TEMPLATE = 'partners/admin/station_stats.html'
NUMBER = Format.number()
PERCENT = Format.percent(decimals=2)
RATING = Format.number(decimals=1)
DAYS_HEIGHT, HOURS_HEIGHT = 140, 120  # the right column's charts
HOUR_TICKS = {hour: f'{hour:02d}' for hour in (0, 6, 12, 18, 23)}  # the column's hour labels ("09:00" in the tooltip)
PERIOD_LABELS = {7: _('7 days'), 30: _('30 days')}
SERVER = _("Your station's server")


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
        'days_chart': days_chart(found.average) if found.reported else None,
        'hours_chart': hours_chart(found.by_hour) if found.reported else None,
        'busiest': busiest_words(found.by_hour.total),
        'chart_empty': NOT_REPORTING if found.average.value is not None else EMPTY_TEXTS['average_listeners'],
        'songs_empty': EMPTY_TEXTS['top_songs'],
        'placeholder': ChartPlaceholder('bar'),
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


def days_chart(average) -> BarChart:
    """Average listeners each day, a bar a day: its server's and Radio Creștin's HLS listeners stacked; a part not
    counted that day (today, before the roll-ups or the HLS recording, the server silent) is left out. No previous
    period: two bars a day don't fit the column (the numbers above compare)."""
    days = [day for day, _value in average.points]
    ticks = spread(len(days), 3 if len(days) <= 7 else 4)
    return BarChart(categories=days, series=listener_chart.split_series(average.servers, average.hls,
                                                                        servers_name=SERVER),
                    height=DAYS_HEIGHT, x_format='date', y_format=NUMBER, legend=True, x_ticks=ticks,
                    label=_('Average listeners each day, by source'))


def hours_chart(by_hour) -> BarChart:
    """Average listeners at each hour of the day (the home's "Busiest hours"), by source, stacked."""
    categories = [f'{hour:02d}:00' for hour in range(len(by_hour.total))]
    series = listener_chart.split_series(list(zip(categories, by_hour.servers, strict=True)),
                                         list(zip(categories, by_hour.hls, strict=True)), servers_name=SERVER)
    return BarChart(categories=categories, series=series, height=HOURS_HEIGHT, y_format=NUMBER, legend=False,
                    x_ticks=HOUR_TICKS, label=_('Average listeners at each hour of the day, by source'))


def spread(count: int, labels: int) -> list[int]:
    """`labels` indexes of `count`, the ends and evenly between: the x labels that fit the column."""
    if count <= labels:
        return list(range(count))
    return sorted({round(index * (count - 1) / (labels - 1)) for index in range(labels)})


def busiest_words(by_hour) -> str:
    """"Most listeners: 09:00–13:00", the four hours in a row with the most; none without listeners."""
    span = stats.busiest_span(by_hour)
    if span is None:
        return ''
    start, end = span
    return _('Most listeners: %(start)s–%(end)s') % {'start': f'{start:02d}:00', 'end': f'{end:02d}:00'}
