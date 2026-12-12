"""Error pages in the admin's look (pages.py). Re-exported here, so the dotted paths projects set stay as they were:
``handler404 = "superapp.apps.admin_portal.errors.page_not_found"``, ``CSRF_FAILURE_VIEW = "...errors.csrf_failure"``."""

from .pages import (
    BUSY_RETRY_SECONDS,
    back_url,
    bad_request,
    busy_answer,
    csrf_failure,
    index_url,
    page_not_found,
    permission_denied,
    server_error,
    sign_in_url,
    too_large_answer,
    too_large_text,
    too_many_requests,
)

__all__ = [
    "BUSY_RETRY_SECONDS",
    "back_url",
    "bad_request",
    "busy_answer",
    "csrf_failure",
    "index_url",
    "page_not_found",
    "permission_denied",
    "server_error",
    "sign_in_url",
    "too_large_answer",
    "too_large_text",
    "too_many_requests",
]
