"""A dashboard's admin URLs (views.py), added by admin-portal's ``extend_superapp_admin_urlpatterns``."""

from __future__ import annotations

from typing import Any

from django.urls import URLPattern, path


def admin_urlpatterns(admin_site: Any) -> list[URLPattern]:
    from ..views import ui_page  # noqa: PLC0415
    from .views import CatalogueView, LayoutView, WidgetView  # noqa: PLC0415

    return [
        # cacheable: a widget answers with its own ETag and max-age (the admin would add never_cache).
        ui_page(WidgetView, "ui/dashboard/<slug:page>/widgets/<slug:slug>/", "ui_dashboard_widget", cacheable=True),
        ui_page(CatalogueView, "ui/dashboard/<slug:page>/add/", "ui_dashboard_catalogue"),
        path("ui/dashboard/<slug:page>/layout/", admin_site.admin_view(LayoutView.as_view()), name="ui_dashboard_layout"),
    ]
