"""The uptime card of the staff Overview and of a station owner's home (overview_widgets.py, partners
dashboard_widgets.py): the period's uptime against the period before, over a line of the percent up in each
interval (services/uptime.py). The intervals before the log began are gaps, and the card says from when uptime is
measured ("Measured since 12 Dec"), so a first day reads as what it is: today's dot, not an empty chart."""
from dataclasses import dataclass
from datetime import datetime
from typing import Any, ClassVar

from django.utils import timezone
from django.utils.formats import date_format
from django.utils.functional import lazy
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.components.charts import Format, LineChart, MetricCard, Series
from superapp.apps.admin_portal.components.charts.base import Chart
from superapp.apps.admin_portal.ui.dashboard.periods import HOUR, MONTH
from superapp.apps.admin_portal.ui.table import short_text

from .services import uptime

PERCENT = Format.percent(decimals=2)
COMPARE = 'chart-compare'
UP = 'chart-5'
CARD_CHART_HEIGHT = 160


def _empty_text() -> str:
    began = uptime.log_started()
    if began is None:
        return gettext('No uptime data yet.')
    return gettext('No uptime data for these dates: uptime is measured from %(day)s.') % {
        'day': date_format(timezone.localtime(began).date(), 'DATE_FORMAT')}


# What the card says over its placeholder when the whole window is before the log began.
EMPTY_TEXT = lazy(_empty_text, str)()


def measured_since(moment: datetime, interval: str) -> str:
    """"Measured since 12 Dec", or since its time too on a chart of hours ("12 Dec, 13:47"), in the language's own
    date formats (Romanian months are lowercase: "12 dec")."""
    local = timezone.localtime(moment)
    if interval == HOUR:
        return gettext('Measured since %(time)s') % {'time': short_text(local)}
    return gettext('Measured since %(day)s') % {'day': short_text(local.date())}


@dataclass(frozen=True, eq=False)
class Captioned(Chart):
    """A chart with a short line over it (the metric card has no place of its own for one)."""

    chart: Any
    caption: str = ''

    template_name: ClassVar[str] = 'radio_crestin/overview/captioned_chart.html'

    def get_context(self) -> dict[str, Any]:
        return {'chart': self.chart, 'caption': self.caption}


def uptime_card(data, query, *, title, info, href=''):
    series = [Series(str(_('Uptime')), data.points, color=UP)]
    if data.compare_points:
        series.append(Series(str(_('Previous period')), data.compare_points, color=COMPARE, dashed=True))
    chart = LineChart(series=series, height=CARD_CHART_HEIGHT, y_format=Format.percent(decimals=1),
                      x_format={HOUR: 'time', MONTH: 'month'}.get(query.window.interval, 'date'), legend=False,
                      y_axis='ends', live=True, label=_('Percent of the time the stations were up in each interval'))
    if data.measured_since is not None:
        chart = Captioned(chart, measured_since(data.measured_since, query.window.interval))
    return MetricCard(title, data.value, PERCENT, previous=data.previous, chart=chart, info=info, href=href,
                      updated=query.updated)
