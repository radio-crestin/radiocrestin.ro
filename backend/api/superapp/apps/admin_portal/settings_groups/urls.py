"""The Settings page's admin URLs, added by admin-portal's ``extend_superapp_admin_urlpatterns``."""

from __future__ import annotations

from typing import Any

from django.urls import URLPattern, path


def admin_urlpatterns(admin_site: Any) -> list[URLPattern]:
    from .views import mail_test_view, settings_page_view, settings_save_view  # noqa: PLC0415

    return [
        path("settings/", settings_page_view(admin_site), name="settings"),
        path("settings/mail/test/", mail_test_view(admin_site), name="settings_mail_test"),
        path("settings/<slug:key>/", settings_save_view(admin_site), name="settings_save"),
    ]
