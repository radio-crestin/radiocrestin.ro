"""The History module of an announcement's page: impressions, and clicks and closes, per day (30 days) or per hour
(48 hours), the totals of both periods, and the CSV download.

Everything reads the rolled-up AnnouncementStatBucket rows, never the raw events: two queries (announcement_stats
.history). The charts are the theme's (server-drawn SVG): impressions on their own, clicks and closes together, as
those are far fewer than impressions.
"""
import csv

from django.http import HttpResponse
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from superapp.apps.admin_portal.components.charts import BarChart, Format, LineChart, Series

from ..models import AnnouncementStatBucket, StatGranularity
from ..models.announcement_events import COUNTER_FIELD_BY_EVENT_TYPE
from ..services.announcement_stat_buckets import DAY_TIME_ZONE

CSV_FIELDS = [*COUNTER_FIELD_BY_EVENT_TYPE.values(), 'unique_viewers', 'unique_clickers']
PERIODS = ('days', 'hours')
CHART_HEIGHT = 180


def _local(moment):
    return moment.astimezone(DAY_TIME_ZONE)


def _x(bucket, period):
    """A day bucket as its Bucharest date; an hour bucket as its start."""
    return _local(bucket.bucket_start).date() if period == 'days' else bucket.bucket_start


def charts(buckets, period):
    """Impressions as bars; clicks and closes as lines on their own scale."""
    xs = [_x(bucket, period) for bucket in buckets]
    how = 'date' if period == 'days' else 'time'
    impressions = BarChart(
        categories=xs, series=[Series(_('Impressions'), list(zip(xs, [b.impressions for b in buckets])))],
        x_format=how, height=CHART_HEIGHT, y_format=Format.compact(), title=_('Impressions'),
    )
    actions = LineChart(
        series=[
            Series(_('Clicks'), list(zip(xs, [b.clicks for b in buckets])), color='chart-2'),
            Series(_('Closes'), list(zip(xs, [b.dismissals for b in buckets])), color='chart-3'),
        ],
        x_format=how, height=CHART_HEIGHT, y_format=Format.compact(), title=_('Clicks and closes'),
    )
    return impressions, actions


def totals(label, buckets):
    impressions = sum(bucket.impressions for bucket in buckets)
    clicks = sum(bucket.clicks for bucket in buckets)
    return {
        'label': label,
        'impressions': impressions,
        'clicks': clicks,
        'closes': sum(bucket.dismissals for bucket in buckets),
        'rate': f'{clicks / impressions * 100:.1f}%' if impressions else '—',
    }


def render(announcement, history, updated_until, period='days', request=None):
    """The History module, from announcement_stats.history()."""
    period = period if period in PERIODS else 'days'
    csv_url = reverse('admin:radio_crestin_announcement_history_csv', args=(announcement.pk,))
    module_url = reverse('admin:radio_crestin_announcement_stats_history', args=(announcement.pk,))
    page_url = reverse('admin:radio_crestin_announcement_change', args=(announcement.pk,))
    updated = (_('Updated every 5 minutes; last update %(when)s.') % {
        'when': timezone.localtime(updated_until).strftime('%d %b %Y %H:%M')} if updated_until
        else _('Not computed yet: it runs every 5 minutes.'))
    tabs = [
        {'key': key, 'label': label, 'current': key == period,
         'href': f'{page_url}?history={key}', 'fragment': f'{module_url}?period={key}'}
        for key, label in (('days', _('Last 30 days')), ('hours', _('Last 48 hours')))
    ]
    return render_to_string('admin/radio_crestin/announcement/history.html', {
        'charts': charts(history[period], period),
        'tabs': tabs,
        'zone_note': _('Days are Bucharest days.') if period == 'days' else '',
        'totals': [totals(_('Last 48 hours'), history['hours']), totals(_('Last 30 days'), history['days'])],
        'updated': updated,
        'csv_day': f'{csv_url}?granularity=day',
        'csv_hour': f'{csv_url}?granularity=hour',
    }, request=request)


def csv_response(announcement, granularity: str) -> HttpResponse:
    """Every stored bucket of one granularity for the announcement, oldest first."""
    if granularity not in StatGranularity.values:
        granularity = StatGranularity.DAY
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{announcement.slug}-{granularity}.csv"'
    writer = csv.writer(response)
    writer.writerow(['start_bucharest', 'start_utc', *CSV_FIELDS])
    rows = (AnnouncementStatBucket.objects.filter(announcement=announcement, granularity=granularity)
            .order_by('bucket_start').values_list('bucket_start', *CSV_FIELDS))
    for start, *counts in rows:
        writer.writerow([_local(start).isoformat(), start.isoformat(), *counts])
    return response
