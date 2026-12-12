"""`{% load ui_charts %}`: a chart object (components/charts/) drawn in a template.

    {% chart revenue %}          the same as {{ revenue }}: the chart's own template, escaped
    {% chart_skeleton 180 %}     a placeholder of that height while a chart loads
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from django import template

from superapp.apps.admin_portal.components.charts import Chart, ChartSkeleton

if TYPE_CHECKING:
    from django.utils.safestring import SafeString

register = template.Library()


@register.simple_tag
def chart(obj: Chart | None) -> SafeString | str:
    return obj.render() if isinstance(obj, Chart) else ""


@register.simple_tag
def chart_skeleton(height: int = 180) -> SafeString:
    return ChartSkeleton(height=int(height)).render()
