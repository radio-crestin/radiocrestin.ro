"""The project's own address, for links that leave the browser (mails, notifications, chat messages).

`SUPERAPP_SITE_URL` is the address people open the project at (`https://admin.example.com`, no path). Every absolute
link the project sends is `web_url(path)`, never built by hand from a request's Host header (which a client sets):

    web_url(reverse("admin:index"))           # https://admin.example.com/portal/
    web_url(order.get_absolute_url())

A project that doesn't set it is fine until it builds such a link: `site_url()` then raises ImproperlyConfigured,
which names the setting. `manage.py check` warns (admin_portal.W106) only about a value that is set and malformed.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

EXAMPLE = "https://admin.example.com"


def site_url_problem(value: object) -> str:
    """What is wrong with a SUPERAPP_SITE_URL value; "" when it is fine or not set."""
    url = str(value or "").strip()
    if not url:
        return ""
    parts = urlsplit(url)
    if parts.scheme not in {"https", "http"} or not parts.netloc:
        return f"SUPERAPP_SITE_URL must start with https:// (or http://) and name a host, e.g. {EXAMPLE}."
    if parts.path.rstrip("/") or parts.query or parts.fragment:
        return f"SUPERAPP_SITE_URL is the site's address without a path, e.g. {EXAMPLE}."
    return ""


def site_url() -> str:
    """`SUPERAPP_SITE_URL` without a trailing slash."""
    value = getattr(settings, "SUPERAPP_SITE_URL", "")
    problem = site_url_problem(value) or (
        "" if value else f"Set SUPERAPP_SITE_URL to the address people open the project at, e.g. {EXAMPLE}."
    )
    if problem:
        raise ImproperlyConfigured(problem)
    return str(value).strip().rstrip("/")


def web_url(path: str) -> str:
    """The absolute link to a page of the project: `web_url("/portal/")`."""
    if not isinstance(path, str) or not path.startswith("/") or path.startswith("//"):
        msg = f"web_url takes a path on this site (starting with one /), not {path!r}."
        raise ValueError(msg)
    return f"{site_url()}{path}"
