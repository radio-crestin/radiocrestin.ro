"""Dashboards of widgets each person arranges (DESIGN_SYSTEM.md §8 Overview): apps register
widgets (registry.py), a page shows them (views.DashboardPage, ui/dashboard/overview.html), each person adds, removes,
reorders and resizes their own (layouts.py, admin_portal.DashboardLayout). The showcase's Overview is a full example
(example/superapp/apps/showcase/widgets.py).

    from superapp.apps.admin_portal.ui.dashboard import register_widget, DashboardPage

    class HomePage(DashboardPage):      # the widgets registered with page="home"
        dashboard = "home"
        title = dashboard_title = _("Overview")
"""

from __future__ import annotations

from typing import Any

from .registry import Rows, Widget, WidgetQuery, register_dashboard_params, register_widget, unregister_widget

__all__ = [
    "DashboardFilters", "DashboardPage", "Rows", "Widget", "WidgetQuery", "register_dashboard_params", "register_widget",
    "unregister_widget",
]


def __getattr__(name: str) -> Any:
    """The page and the filter form load on first use: registering widgets from an app's ``ready()`` imports no view."""
    if name == "DashboardPage":
        from .views import DashboardPage  # noqa: PLC0415

        return DashboardPage
    if name == "DashboardFilters":
        from .filters import DashboardFilters  # noqa: PLC0415

        return DashboardFilters
    raise AttributeError(name)
