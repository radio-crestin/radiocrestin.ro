"""System checks of the admin portal."""

from collections.abc import Iterable

from django.conf import settings
from django.contrib.admin.sites import AdminSite, all_sites
from django.core import checks
from django.core.exceptions import ImproperlyConfigured

POST_ONLY_HINT = (
    "The installed django-unfold no longer exposes what the POST-only action guard needs. Install the supported "
    "version from the admin portal's requirements.txt, or update the component."
)


def post_only_action_errors(sites: Iterable[AdminSite]) -> list[checks.CheckMessage]:
    """admin_portal.E001 for every admin whose actions the POST-only guard can't cover."""
    errors: list[checks.CheckMessage] = []
    for site in sites:
        for model_admin in site._registry.values():
            problems = getattr(model_admin, "post_only_action_problems", None)
            if problems is None:
                continue
            for problem in problems():
                errors.append(checks.Error(problem, hint=POST_ONLY_HINT, obj=type(model_admin), id="admin_portal.E001"))
    return errors


@checks.register(checks.Tags.admin, checks.Tags.security)
def check_post_only_actions(app_configs=None, **kwargs) -> list[checks.CheckMessage]:
    return post_only_action_errors(all_sites)


def body_limit_errors(value) -> list[checks.CheckMessage]:
    """admin_portal.E002 when SUPERAPP_BODY_LIMITS names no limit the body limit middleware can use."""
    from .body_limit import parse_limits  # noqa: PLC0415

    try:
        parse_limits(value)
    except ImproperlyConfigured as exc:
        return [
            checks.Error(str(exc), hint="See the admin portal's README, Request body limits.", id="admin_portal.E002")
        ]
    return []


@checks.register(checks.Tags.security)
def check_body_limits(app_configs=None, **kwargs) -> list[checks.CheckMessage]:
    return body_limit_errors(getattr(settings, "SUPERAPP_BODY_LIMITS", None))


@checks.register(checks.Tags.templates, checks.Tags.security)
def check_offline_assets(app_configs=None, **kwargs) -> list[checks.CheckMessage]:
    """admin_portal.E003 for every script, stylesheet, font or image a template or stylesheet loads from another
    host (offline_assets.py): pages load them from the project's own static files."""
    from .offline_assets import external_assets  # noqa: PLC0415

    return [
        checks.Error(
            f"{path}:{line} loads {address} from another host.",
            hint="Put the file in the app's static folder at an exact version (vendor.json) and load it with "
            "{% static %}: projects run without internet access and their policy names no other host.",
            id="admin_portal.E003",
        )
        for path, line, address in external_assets()
    ]
