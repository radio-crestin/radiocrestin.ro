"""Error pages in the admin's look: 400, 403, 404, 413, 429, 500, 503 and a refused form (CSRF).

Django's own error pages are unstyled, and its default handlers render a project's ``404.html`` with
whatever context processors are set up. These render ``admin_portal/errors/<status>.html`` (and
``csrf.html``): the sign-in page's card (``admin_portal/layouts/auth.html``) in the project's theme,
each with a way back (the page the person came from, only when it is this site; the admin's start
page; or the sign-in page with ``next`` when the session ended). They render without the database,
the session or context processors, so the 500 page also renders while the database is down; when
even that fails the answer is the status in plain words. They never show a traceback, the
exception's text or the requested path. A request that accepts JSON gets JSON for 413, 429 and 503.

A project's own ``404.html`` (Django's default handler renders it) or ``429.html`` (allauth renders it
for its rate limits) gets this look from one line: ``{% extends "admin_portal/errors/404.html" %}``
(or ``429.html``).

Opt-in: nothing changes until the project wires them, in its root URLconf (``superapp/urls.py``)::

    handler400 = "superapp.apps.admin_portal.errors.bad_request"
    handler403 = "superapp.apps.admin_portal.errors.permission_denied"
    handler404 = "superapp.apps.admin_portal.errors.page_not_found"
    handler500 = "superapp.apps.admin_portal.errors.server_error"

and in its settings: ``CSRF_FAILURE_VIEW = "superapp.apps.admin_portal.errors.csrf_failure"``.
``too_many_requests`` is a 429 view for rate limiters; ``too_large_answer`` and ``busy_answer`` are
the body limit's answers (body_limit.py).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.urls import NoReverseMatch, reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext, gettext_lazy
from django.views.decorators.csrf import csrf_exempt

if TYPE_CHECKING:
    from django.http import HttpRequest

logger = logging.getLogger(__name__)
TEMPLATES = "admin_portal/errors/{}.html"
# When even the styled page fails: the status in plain words.
PLAIN = {
    400: gettext_lazy("Bad request."),
    403: gettext_lazy("You may not open this page."),
    404: gettext_lazy("This page does not exist."),
    413: gettext_lazy("Too large: choose a smaller file."),
    429: gettext_lazy("Too many requests: wait a moment."),
    500: gettext_lazy("Something went wrong. Try again in a moment."),
    503: gettext_lazy("The site is busy. Wait a few seconds, then try again."),
}
BUSY_RETRY_SECONDS = 5


def _theme() -> dict[str, Any]:
    """The admin's name and colours from the UNFOLD settings, and the project's theme (SUPERAPP_THEME). No request,
    no database: only settings."""
    unfold_settings = getattr(settings, "UNFOLD", None) or {}
    colors: dict[str, dict[str, str]] = {}
    try:
        from unfold.settings import get_config  # noqa: PLC0415
        from unfold.utils import convert_color  # noqa: PLC0415

        # unfold's defaults (base, font colours) merged with the project's, as unfold's own pages get them.
        for name, weights in (get_config().get("COLORS") or {}).items():
            if isinstance(weights, dict):  # a callable (per request) is left to unfold's own colours
                colors[name] = {str(weight): convert_color(str(value)) for weight, value in weights.items()}
    except Exception:  # noqa: BLE001 - an error page must render; it falls back to unfold's own colours
        colors = {}
    title = unfold_settings.get("SITE_TITLE")
    title = getattr(title, "fallback", title)  # the settings groups' SiteName: the project's name, no database read
    from ..themes import context as theme_context  # noqa: PLC0415 - the project's theme (settings only)

    return {
        "colors": colors,
        "site_title": "" if title is None or callable(title) else title,
        **theme_context(None),  # type: ignore[arg-type]
    }


def _page(request: HttpRequest | None, status: int, template: str | None = None, **context: Any) -> HttpResponse:
    """The page for `status`, rendered without the request (no context processors, no session, no database);
    the status in plain words when even that fails."""
    template = template or TEMPLATES.format(status)
    try:
        content = render_to_string(template, {**_theme(), "status": status, **context})
    except Exception:
        logger.exception("The %s error page could not be rendered", status)
        text = str(PLAIN.get(status, PLAIN[500]))
        return HttpResponse(text, status=status, content_type="text/plain; charset=utf-8")
    return HttpResponse(content, status=status)


def index_url() -> str:
    """The admin's start page; the site's root when it has none."""
    try:
        return reverse("admin:index")
    except NoReverseMatch:
        return "/"


def _same_site(request: HttpRequest, url: str) -> bool:
    try:
        host = request.get_host()
    except Exception:  # noqa: BLE001 - DisallowedHost: then nothing is "this site"
        return False
    return bool(url) and url_has_allowed_host_and_scheme(url, allowed_hosts={host}, require_https=request.is_secure())


def back_url(request: HttpRequest) -> str:
    """Where the request came from, when that is this site; else the admin's start page."""
    referer = request.headers.get("Referer", "")
    return referer if _same_site(request, referer) else index_url()


def _this_page(request: HttpRequest) -> str:
    """The requested page (path and query) to load again, when it is a path of this site."""
    path = request.get_full_path()
    return path if path.startswith("/") and _same_site(request, path) else index_url()


def sign_in_url(next_url: str) -> str:
    """The sign-in page, coming back to `next_url`'s page after it."""
    from django.shortcuts import resolve_url  # noqa: PLC0415

    parts = urlsplit(next_url)
    after = parts.path + (f"?{parts.query}" if parts.query else "")
    try:
        login = resolve_url(settings.LOGIN_URL)
    except NoReverseMatch:
        return index_url()
    return f"{login}?{urlencode({'next': after or index_url()})}"


def _signed_in(request: HttpRequest) -> bool:
    """Whether the request's user is signed in; False when that can't be told (no auth middleware, no database)."""
    try:
        return bool(getattr(request, "user", None) is not None and request.user.is_authenticated)
    except Exception:  # noqa: BLE001 - an error page must render
        return False


def _wants_json(request: HttpRequest) -> bool:
    return "application/json" in request.headers.get("Accept", "")


def bad_request(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    """handler400. A form over DATA_UPLOAD_MAX_MEMORY_SIZE (RequestDataTooBig) gets the 413 page."""
    from django.core.exceptions import RequestDataTooBig  # noqa: PLC0415

    if isinstance(exception, RequestDataTooBig):
        most = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
        return too_large_answer(request, most if most is not None else None)
    return _page(request, 400, back_url=back_url(request), home_url=index_url())


def permission_denied(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    """handler403. Not signed in: the way back is the sign-in page, then this page."""
    if _signed_in(request):
        return _page(request, 403, back_url=back_url(request), home_url=index_url())
    return _page(
        request,
        403,
        back_url=sign_in_url(request.get_full_path()),
        back_text=gettext("Sign in"),
        home_url=index_url(),
        signed_out=True,
    )


def page_not_found(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    """handler404. The requested path is never echoed (it may come from a crafted link)."""
    return _page(request, 404, back_url=back_url(request), home_url=index_url())


def server_error(request: HttpRequest) -> HttpResponse:
    """handler500: no request data, no database, no traceback."""
    return _page(request, 500, back_url=_this_page(request), back_text=gettext("Try again"), home_url=index_url())


def csrf_failure(request: HttpRequest, reason: str = "") -> HttpResponse:
    """CSRF_FAILURE_VIEW: a stale tab, a cookie from before a restart, or a form posted from elsewhere. Nothing
    was done; the way back loads the page again (a fresh form and token). The reason only shows with DEBUG on."""
    logger.warning("Form refused (CSRF): %r %r", request.path, reason[:200])
    return _page(
        request,
        403,
        TEMPLATES.format("csrf"),
        back_url=_this_page(request) if request.method in ("GET", "HEAD") else back_url(request),
        back_text=gettext("Load the page again"),
        home_url=index_url(),
        reason=reason if settings.DEBUG else "",
    )


@csrf_exempt
def too_many_requests(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    """429 for rate limiters (a view, or a library's handler that takes `request, exception`).
    Not signed in: the way back is the sign-in page."""
    if _wants_json(request):
        return JsonResponse({"ok": False, "message": str(PLAIN[429])}, status=429)
    signed_in = _signed_in(request)
    return _page(
        request,
        429,
        back_url=back_url(request) if signed_in else sign_in_url(index_url()),
        back_text="" if signed_in else gettext("Back to sign-in"),
        home_url=index_url(),
    )


def too_large_text(most: int | None) -> str:
    """What the person reads when a body was refused: how much the page takes and what to do.
    `most`: the bytes the page takes; 0: sign in first; None: no length given."""
    from django.template.defaultfilters import filesizeformat  # noqa: PLC0415

    if most == 0:
        return gettext(
            "Sign in first: before that, this page takes only a few kilobytes. Your session may have ended: sign "
            "in again, then send it again."
        )
    if most is None:
        return gettext(
            "This request didn't say how large it is, so it was refused unread. Send it again from the page; a "
            "script must send a Content-Length."
        )
    return gettext(
        "This page takes at most %(most)s at once. Choose a smaller file, or send fewer files at once. If it "
        "must go in as it is, ask your administrator: the limit is a setting of the site."
    ) % {"most": filesizeformat(most)}


def too_large_answer(request: HttpRequest, most: int | None) -> HttpResponse:
    """413 in words: as JSON for a script that asks for it, else the page with the way back
    (sign in first when the session ended)."""
    text = too_large_text(most)
    if _wants_json(request):
        return JsonResponse({"ok": False, "message": text}, status=413)
    back = back_url(request)
    if most == 0:
        return _page(
            request,
            413,
            heading=gettext("Sign in first."),
            text=text,
            back_url=sign_in_url(back),
            back_text=gettext("Sign in"),
            home_url=index_url(),
        )
    return _page(request, 413, text=text, back_url=back, home_url=index_url())


def busy_answer(request: HttpRequest, *, own_uploads: bool = False) -> HttpResponse:
    """503 with Retry-After: too many request bodies are arriving at once in this process (body_limit.py);
    `own_uploads`: the person's own uploads still arriving hold all the places their account may."""
    words = {}
    if own_uploads:
        words = {
            "heading": gettext("Your other upload is still arriving."),
            "text": gettext("Try again once your other upload has finished."),
        }
    if _wants_json(request):
        message = words.get("text") or str(PLAIN[503])
        response: HttpResponse = JsonResponse({"ok": False, "message": message}, status=503)
    else:
        response = _page(request, 503, back_url=back_url(request), home_url=index_url(), **words)
    response["Retry-After"] = str(BUSY_RETRY_SECONDS)
    return response
