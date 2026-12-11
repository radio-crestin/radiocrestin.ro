"""admin_portal.E001: every admin's actions are covered by the POST-only guard (utils/post_actions.py)."""

from collections.abc import Iterable

from django.contrib.admin.sites import AdminSite, all_sites
from django.core import checks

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
