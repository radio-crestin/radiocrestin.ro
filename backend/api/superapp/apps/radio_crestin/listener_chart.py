"""The listener charts of the staff Overview and a station owner's pages (overview_widgets.py, partners
dashboard_widgets.py and views/station_stats.py): in each interval, the listeners the stations' servers report and
Radio Creștin's own (HLS) stacked, so a column is their total (each and the total on hover), and the period before
as a dashed line of its total. A part not known in an interval (the HLS recording hadn't begun, the server sent no
count) is left out of the column, not drawn as 0. The colours are "Listening now"'s."""
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.components.charts import BarChart, Format, Series
from superapp.apps.admin_portal.ui.dashboard.periods import HOUR, MONTH

SERVERS_COLOR, HLS_COLOR, COMPARE = 'chart-2', 'chart-1', 'chart-compare'
HLS = _('Radio Creștin (HLS)')
SERVERS = _("Stations' servers")


def x_format(interval):
    return {HOUR: 'time', MONTH: 'month'}.get(interval, 'date')


def split_series(servers, hls, *, servers_name=SERVERS):
    return [Series(str(servers_name), servers, color=SERVERS_COLOR), Series(str(HLS), hls, color=HLS_COLOR)]


def split_chart(metric, interval, *, height, label, servers_name=SERVERS, y_format=None, **options) -> BarChart:
    """A listener Metric (services/overview.py) with its parts, stacked by interval."""
    series = split_series(metric.servers, metric.hls, servers_name=servers_name)
    if metric.compare_points:
        series.append(Series(str(_('Previous period')), metric.compare_points, color=COMPARE, dashed=True))
    return BarChart(categories=[bucket for bucket, _value in metric.points], series=series, height=height,
                    x_format=x_format(interval), y_format=y_format or Format.number(), label=label, **options)
