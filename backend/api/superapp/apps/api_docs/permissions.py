"""Who may open the API docs page and its documents."""

from __future__ import annotations

from typing import Any

from django.conf import settings

DEFAULT_PERMISSION = "api_docs.view_api_docs"


def may_view(user: Any) -> bool:
    """Active superusers always; other active staff users with ``SUPERAPP_API_DOCS_PERMISSION`` (default
    ``api_docs.view_api_docs``), or every active staff user when the setting is ``None``."""
    if user is None or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    if not getattr(user, "is_staff", False):
        return False
    permission = getattr(settings, "SUPERAPP_API_DOCS_PERMISSION", DEFAULT_PERMISSION)
    return permission is None or user.has_perm(permission)


def may_view_request(request: Any) -> bool:
    """``may_view`` for the request's user: the sidebar item's ``permission``."""
    return may_view(getattr(request, "user", None))
