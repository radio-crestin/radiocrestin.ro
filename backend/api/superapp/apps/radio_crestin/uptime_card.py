"""The uptime card of the staff Overview and of a station owner's home (overview_widgets.py, partners
dashboard_widgets.py): the period's uptime against the period before, over bars of the minutes down per interval
(services/uptime.py)."""
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.components.charts import BarChart, Format, MetricCard, Series
from superapp.apps.admin_portal.ui.dashboard.periods import HOUR, MONTH

PERCENT = Format.percent(decimals=2)
MINUTES = Format.number()
COMPARE = 'chart-compare'
DOWN = 'chart-4'
CARD_CHART_HEIGHT = 160
# Outages are recorded from the day their log was added (no history before it).
EMPTY_TEXT = _('Uptime is recorded from the day this card was added: nothing for these dates')


def uptime_card(data, query, *, title, info, href=''):
    categories = [bucket for bucket, _minutes in data.points]
    series = [Series(str(_('Minutes down')), data.points, color=DOWN)]
    if data.compare_points:
        series.append(Series(str(_('Previous period')), data.compare_points, color=COMPARE, dashed=True))
    chart = BarChart(categories=categories, series=series, height=CARD_CHART_HEIGHT, y_format=MINUTES,
                     x_format={HOUR: 'time', MONTH: 'month'}.get(query.window.interval, 'date'), legend=False,
                     label=_('Minutes down in each interval'))
    return MetricCard(title, data.value, PERCENT, previous=data.previous, chart=chart, info=info, href=href,
                      updated=query.updated)
