"""System checks of the admin theme: the middleware it relies on, in its place; the import limits."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core import checks

HTMX = "superapp.apps.admin_portal.ui.htmx.HtmxMiddleware"
ICONS = "superapp.apps.admin_portal.ui.material_icons.MaterialIconsMiddleware"
MESSAGES = "django.contrib.messages.middleware.MessageMiddleware"
LANGUAGE = "superapp.apps.admin_portal.ui.preferences.LanguagePreferenceMiddleware"
LOCALE = "django.middleware.locale.LocaleMiddleware"
AUTHENTICATION = "django.contrib.auth.middleware.AuthenticationMiddleware"
HINT = "admin_portal's settings.py adds it; a project that sets MIDDLEWARE after the apps' settings ran drops it."


@checks.register()
def check_theme_middleware(app_configs: Any = None, **kwargs: Any) -> list[checks.CheckMessage]:
    middleware = list(getattr(settings, "MIDDLEWARE", []))
    problems = []
    for name in (HTMX, ICONS):
        if name not in middleware:
            problems.append(
                checks.Warning(f"The admin theme needs {name} in MIDDLEWARE.", hint=HINT, id="admin_portal.W101")
            )
    if HTMX in middleware and MESSAGES in middleware and middleware.index(HTMX) < middleware.index(MESSAGES):
        problems.append(
            checks.Warning(
                f"{HTMX} must come after {MESSAGES}: it reads the messages for its toasts.", id="admin_portal.W102"
            )
        )
    if LOCALE in middleware:
        if LANGUAGE not in middleware:
            problems.append(
                checks.Warning(
                    f"The account menu's language needs {LANGUAGE} in MIDDLEWARE.", hint=HINT, id="admin_portal.W104"
                )
            )
        elif any(
            name in middleware and middleware.index(LANGUAGE) < middleware.index(name)
            for name in (LOCALE, AUTHENTICATION)
        ):
            problems.append(
                checks.Warning(
                    f"{LANGUAGE} must come after {LOCALE} and {AUTHENTICATION}: it overrides the browser's language "
                    "with the signed-in person's own.",
                    id="admin_portal.W105",
                )
            )
    return problems


@checks.register()
def check_site_url(app_configs: Any = None, **kwargs: Any) -> list[checks.CheckMessage]:
    """SUPERAPP_SITE_URL (ui/links.py), only when it is set: a project without it is told when a link is built."""
    from superapp.apps.admin_portal.ui.links import site_url_problem  # noqa: PLC0415

    problem = site_url_problem(getattr(settings, "SUPERAPP_SITE_URL", ""))
    if problem:
        return [checks.Warning(problem, id="admin_portal.W106")]
    return []


@checks.register()
def check_import_limits(app_configs: Any = None, **kwargs: Any) -> list[checks.CheckMessage]:
    """The import limits (ui/exchange_formats.py), when set: a whole number above zero. Never "no limit"."""
    from superapp.apps.admin_portal.ui.exchange_formats import LIMIT_SETTINGS  # noqa: PLC0415

    names = [*LIMIT_SETTINGS, "SUPERAPP_IMPORT_UPLOAD_LIFETIME"]
    problems = []
    for name in names:
        value = getattr(settings, name, None)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value <= 0):
            problems.append(
                checks.Error(
                    f"{name} must be a whole number above zero (or unset for the default), not {value!r}.",
                    id="admin_portal.E107",
                )
            )
    return problems
