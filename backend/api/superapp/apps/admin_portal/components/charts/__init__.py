"""Dashboard charts drawn on the server as SVG from the theme's tokens: no chart library on the page
(themes/dashboard/DESIGN_SYSTEM.md §12, components/README.md).

    from superapp.apps.admin_portal.components.charts import (
        Series, Format, LineChart, AreaChart, BarChart, Sparkline, MeterChart, DonutChart, MetricCard, ChartSkeleton,
        ChartPlaceholder)

    chart = LineChart(series=[Series(_("Gross volume"), points)], y_format=Format.currency("EUR"))

Each object renders itself in a template, `{{ chart }}` or `{% load ui_charts %}{% chart chart %}`, through its own
template in themes/base/templates/components/charts/, so Django escapes every name and label. One Alpine component
(elChart, js/components/charts/chart.js) adds the hover crosshair or band, the tooltip and the arrow keys.
"""

from .area import AreaChart
from .bar import BarChart
from .base import Chart
from .donut import DonutChart
from .formats import Format
from .line import LineChart
from .meter import MeterChart
from .metric_card import MetricCard
from .placeholder import ChartPlaceholder
from .series import COLORS, Series
from .skeleton import ChartSkeleton
from .sparkline import Sparkline

__all__ = [
    "COLORS",
    "AreaChart",
    "BarChart",
    "Chart",
    "ChartPlaceholder",
    "ChartSkeleton",
    "DonutChart",
    "Format",
    "LineChart",
    "MeterChart",
    "MetricCard",
    "Series",
    "Sparkline",
]
