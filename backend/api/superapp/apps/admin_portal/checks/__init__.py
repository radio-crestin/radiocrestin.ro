"""System checks of the admin portal: one module per check, registered when this package is imported
(apps.py ready()). The admin theme's checks are in ui/checks.py; admin_portal.E005 (``rich_text_fields``) is an admin's
own check, run with Django's admin checks (admin/rich_text.py)."""

from .body_limits import body_limit_errors, check_body_limits
from .moved_modules import check_moved_modules
from .offline_assets import check_offline_assets
from .post_only_actions import POST_ONLY_HINT, check_post_only_actions, post_only_action_errors

__all__ = [
    "POST_ONLY_HINT",
    "body_limit_errors",
    "check_body_limits",
    "check_moved_modules",
    "check_offline_assets",
    "check_post_only_actions",
    "post_only_action_errors",
]
