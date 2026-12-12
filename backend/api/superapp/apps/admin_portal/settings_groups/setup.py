"""admin-portal's settings call ``extend_settings`` once, at their end: the app, its middleware, the mail backend, the
site name from General and the Settings page's sidebar item."""

from __future__ import annotations

from typing import Any

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from ..package import APP, here

SETTINGS_APP = here(".settings_groups")
MAIL_BACKEND = f"{SETTINGS_APP}.mail.EmailBackend"
CONSOLE_MAIL = "django.core.mail.backends.console.EmailBackend"
TIME_ZONE_MIDDLEWARE = f"{SETTINGS_APP}.general.TimeZoneMiddleware"
DEFAULT_SIDEBAR_GROUP = "administration"


def _insert_after(items: list[str], anchor: str, value: str) -> None:
    if value in items:
        return
    items.insert(items.index(anchor) + 1 if anchor in items else len(items), value)


def extend_settings(main_settings: dict[str, Any]) -> None:
    from ..sidebar import add_sidebar_item, register_sidebar_group  # noqa: PLC0415
    from .general import SiteName  # noqa: PLC0415

    _insert_after(main_settings["INSTALLED_APPS"], APP, SETTINGS_APP)
    # The time zone set in General, on every page. After the authentication middleware: nothing before it shows times.
    _insert_after(
        main_settings["MIDDLEWARE"], "django.contrib.auth.middleware.AuthenticationMiddleware", TIME_ZONE_MIDDLEWARE
    )
    # Mail through Settings > Mail. A project or app that sets EMAIL_BACKEND itself keeps its own (and Settings hides
    # Mail). While Mail is off it goes through the fallback: Django's SMTP backend when the project names a server
    # (EMAIL_HOST), else the console backend, so mail without a configured provider is printed to the log, never sent
    # (and never fails against localhost).
    main_settings.setdefault("EMAIL_BACKEND", MAIL_BACKEND)
    if main_settings["EMAIL_BACKEND"] == MAIL_BACKEND and main_settings.get("EMAIL_HOST", "localhost") == "localhost":
        main_settings.setdefault("SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND", CONSOLE_MAIL)

    # The site name set in General, else the project's (SUPERAPP_SITE_NAME).
    unfold = main_settings.setdefault("UNFOLD", {})
    for key in ("SITE_HEADER", "SITE_TITLE"):
        if not isinstance(unfold.get(key), SiteName):
            unfold[key] = SiteName(unfold.get(key))

    group = main_settings.get("SUPERAPP_SETTINGS_SIDEBAR_GROUP", DEFAULT_SIDEBAR_GROUP)
    if group:
        if group == DEFAULT_SIDEBAR_GROUP:
            register_sidebar_group(main_settings, DEFAULT_SIDEBAR_GROUP, _("Administration"), order=900)
        add_sidebar_item(
            main_settings,
            group,
            {
                "title": _("Settings"),
                "icon": "settings",
                "link": reverse_lazy("admin:settings"),
                "permission": f"{SETTINGS_APP}.registry.may_view_settings",
            },
            order=10,
        )
