"""admin_portal.E002: SUPERAPP_BODY_LIMITS names limits the body limit middleware can use (middleware/body_limit.py)."""

from django.conf import settings
from django.core import checks
from django.core.exceptions import ImproperlyConfigured


def body_limit_errors(value) -> list[checks.CheckMessage]:
    """admin_portal.E002 when SUPERAPP_BODY_LIMITS names no limit the body limit middleware can use."""
    from ..middleware.body_limit import parse_limits  # noqa: PLC0415

    try:
        parse_limits(value)
    except ImproperlyConfigured as exc:
        return [
            checks.Error(str(exc), hint="See superapp/apps/admin_portal/middleware/body_limit.py.", id="admin_portal.E002")
        ]
    return []


@checks.register(checks.Tags.security)
def check_body_limits(app_configs=None, **kwargs) -> list[checks.CheckMessage]:
    return body_limit_errors(getattr(settings, "SUPERAPP_BODY_LIMITS", None))
