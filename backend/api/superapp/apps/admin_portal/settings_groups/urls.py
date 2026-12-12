"""The Settings pages' admin URLs, added by admin-portal's ``extend_superapp_admin_urlpatterns``.

``admin:settings_save`` is the group's page under its older name (the URL a group's form posted to before groups had
pages of their own): both names reverse to settings/<key>/. ``admin:settings_personal`` (settings/personal/, the
older one-page personal settings) goes to Personal details (``admin:settings_profile``), whose sections' forms post to
``admin:settings_profile_edit`` (profile.py).
"""

from __future__ import annotations

from typing import Any

from django.urls import URLPattern, path
from django.views.generic import RedirectView


def admin_urlpatterns(admin_site: Any) -> list[URLPattern]:
    from ..ui.views import ui_page  # noqa: PLC0415
    from .personal_pages import (  # noqa: PLC0415
        AppearanceSettingsPage,
        NotificationsSettingsPage,
        ProfileSectionEditView,
        ProfileSettingsPage,
        apply_appearance,
        apply_notification,
    )
    from .views import SettingsGroupPage, SettingsIndexPage, mail_test_view  # noqa: PLC0415

    group_page = admin_site.admin_view(SettingsGroupPage.as_view())
    personal = admin_site.admin_view(RedirectView.as_view(pattern_name="admin:settings_profile"))
    return [
        ui_page(SettingsIndexPage, "settings/", "settings"),
        path("settings/personal/", personal, name="settings_personal"),
        ui_page(ProfileSettingsPage, "settings/personal/profile/", "settings_profile"),
        path(
            "settings/personal/profile/<slug:key>/edit/",
            admin_site.admin_view(ProfileSectionEditView.as_view()),
            name="settings_profile_edit",
        ),
        ui_page(AppearanceSettingsPage, "settings/personal/appearance/", "settings_appearance"),
        ui_page(NotificationsSettingsPage, "settings/personal/notifications/", "settings_notifications"),
        path(
            "settings/personal/appearance/apply/",
            admin_site.admin_view(apply_appearance),
            name="settings_appearance_apply",
        ),
        path(
            "settings/personal/notifications/apply/",
            admin_site.admin_view(apply_notification),
            name="settings_notifications_apply",
        ),
        path("settings/mail/test/", mail_test_view(admin_site), name="settings_mail_test"),
        path("settings/<slug:key>/", group_page, name="settings_group"),
        path("settings/<slug:key>/", group_page, name="settings_save"),
    ]
