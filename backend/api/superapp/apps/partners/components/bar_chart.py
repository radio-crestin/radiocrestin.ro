"""The admin theme's bar chart (admin_portal/components/charts/bar.py: SVG drawn on the server, hover and arrow keys
by its elChart script, no inline script or style) with the words screen readers hear in Romanian: the theme's are
English, and the portal is not translated through gettext."""
from dataclasses import dataclass
from typing import Any, ClassVar

from superapp.apps.admin_portal.components.charts import BarChart


@dataclass(frozen=True, eq=False)
class PortalBarChart(BarChart):
    x_title: str = ''  # the data table's first column ("Ziua", "Ora")

    template_name: ClassVar[str] = 'partners/charts/bar.html'

    def get_context(self) -> dict[str, Any]:
        context = super().get_context()
        if not context['empty']:
            context['table'] = {**context['table'], 'head': [self.x_title, *context['table']['head'][1:]]}
        return context
