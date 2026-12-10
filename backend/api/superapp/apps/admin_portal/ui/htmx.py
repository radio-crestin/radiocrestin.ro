"""htmx on the server (README.md "Pages"): what a request wants, and what the
response must look like for htmx. No dependency: django-htmx would add a
package for these few lines.

`request.htmx` (HtmxDetails): `request` (any htmx request), `boosted`
(hx-boost navigation), `target` (the id of the element it fills),
`partial` (a fragment, not a page), `current_url`.

HtmxMiddleware:
- **Partials.** An htmx request for a fragment whose target is the id of a
  partial defined in the page's template (`{% partialdef <id> inline %}`)
  gets only that partial: the same view, the same context, one template.
  Without such a partial it gets the whole page (the client's hx-select
  still picks its part).
- **Redirects.** An htmx request can't follow a redirect itself (the XHR
  would follow it silently into the target). A redirect becomes
  `HX-Location` (boost-safe pages: htmx loads it into the page) or
  `HX-Redirect` (a full load); the sign-in page always loads fully, so an
  expired session ends on the sign-in page, back where it was afterwards
  (`next=`: never the page the redirect itself leads to). Where the request
  comes from is the browser's word (`HX-Current-URL`, `came_from`): one that
  is no address counts as none.
- **Messages.** A fragment carries the request's messages out of band into
  the toast region (`ui/shell/toasts_oob.html`).
- **Boost guard.** Boosted navigation to a page that can't be swapped in
  (Unfold's change forms initialise their widgets on page load) answers
  `HX-Redirect` before the view runs: the browser loads it fully.
- **Confirming it is you.** `REAUTH_DIALOG` (set by the authentication
  app): a step-up the page needs (a redirect to the confirmation page, or a
  boosted page that needs one) answers with that check as a dialog over the
  page instead; the original request goes on once it is confirmed.
  `REAUTH_NOW`: a request that confirmed inside itself (an action sent with
  its code) tells the page the window's seconds on its answer
  (`HX-Trigger: ui-reauth-confirmed`, also on a redirect rewritten here), so
  the top bar shows "Confirmed · 5 min left" without a page load.
  `REAUTH_PASSKEY_SCRIPT`: the script a passkey button loads, which the page
  shell names (`ui_passkey_script`).
- **No speculation into actions.** A prefetch or prerender (`Sec-Purpose:
  prefetch...`, the speculation rules' hover) is answered only for plain
  pages (our UIPages, the dashboard, lists, record pages, history); any other
  view (an Unfold action that changes something on GET) is refused before
  it runs, so resting the pointer on a link never acts.
- **Live polls are not activity.** A live region's own refresh (`X-UI-Live:
  1`, `js/components/live.js`) doesn't keep the session alive: the session
  remembers its last other request, and a poll after more than the idle
  time (SESSION_COOKIE_AGE) ends it, as an expired session.
- **Back** (`HX-History-Restore-Request`): only a boost-safe page answers
  (its content, skeleton.html); a page that can't be swapped in, or a
  redirect (an expired session, a step-up), answers 409 so the browser
  loads it fully (motion.js).
- `Vary: HX-Request, HX-Target, HX-Boosted, HX-History-Restore-Request` on
  every HTML response, so a fragment is never served from a cache as a page
  or the other way round.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from functools import wraps
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.contrib.messages import get_messages
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import resolve_url
from django.template import TemplateDoesNotExist
from django.template.loader import get_template, render_to_string
from django.urls import Resolver404, resolve, reverse
from django.utils.cache import patch_vary_headers
from django.utils.http import url_has_allowed_host_and_scheme

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.http import HttpRequest
    from django.template.response import TemplateResponse
    from django.urls import ResolverMatch

VARY = ("HX-Request", "HX-Target", "HX-Boosted", "HX-History-Restore-Request")
# (request, redirect location or None for the boost guard) -> the dialog, or
# None when no confirmation is needed (authentication/utilities/reauth.py dialog_hook).
REAUTH_DIALOG: Callable[[HttpRequest, str | None], HttpResponse | None] | None = None
# request -> seconds the confirmation still counts, 0 when it doesn't (the
# top bar's "Confirmed · 4 min left"; authentication/utilities/reauth.py seconds_left).
REAUTH_LEFT: Callable[[HttpRequest], int] | None = None
# request -> those seconds when this very request confirmed with the second
# factor (reauth.py confirmed_now), else 0: its answer tells the page.
REAUTH_NOW: Callable[[HttpRequest], int] | None = None
# The static name of the script the dialog's passkey button needs (the
# page shell names its address, <body data-passkey-script>; the authentication
# app sets it, so the shell names no app's file).
REAUTH_PASSKEY_SCRIPT = ""
CONFIRMED_EVENT = "ui-reauth-confirmed"  # (js/components/confirmed.js)
REDIRECTS = frozenset({301, 302, 303, 307, 308})
# Session key: when this session last made a request that wasn't a live poll.
ACTIVE_AT = "admin_portal_ui_active_at"  # kept in sessions: fixed
ACTIVE_EVERY = 60  # seconds
# Admin views that only show something (a GET never changes anything).
PLAIN_ADMIN_VIEWS = frozenset({"index", "changelist_view", "change_view", "history_view"})


def is_htmx(request: Any) -> bool:
    """Whether this request is an htmx one (HX-Request). `request.htmx` is
    there on every request (the middleware sets it), so its presence says
    nothing (`getattr(request, "htmx", None)` was always true)."""
    found = getattr(request, "htmx", None)
    return bool(getattr(found, "request", False))


@dataclass(frozen=True)
class HtmxDetails:
    request: bool = False
    boosted: bool = False
    target: str | None = None
    trigger: str | None = None
    current_url: str | None = None
    history_restore: bool = False

    @classmethod
    def from_headers(cls, headers: Any) -> HtmxDetails:
        if headers.get("HX-Request") != "true":
            return cls()
        return cls(
            request=True,
            boosted=headers.get("HX-Boosted") == "true",
            target=headers.get("HX-Target") or None,
            trigger=headers.get("HX-Trigger") or None,
            current_url=headers.get("HX-Current-URL") or None,
            history_restore=headers.get("HX-History-Restore-Request") == "true",
        )

    @property
    def partial(self) -> bool:
        """It wants a fragment of the page, not a page."""
        return self.request and not self.boosted and not self.history_restore

    @property
    def main_only(self) -> bool:
        """A boosted swap of the page's content (the sidebar's links), or
        Back (htmx fetches the page again for its history element,
        #main-content): the response needs only the title and the content,
        plus what goes out of band (skeleton.html)."""
        return (self.boosted and self.target == "main-content") or self.history_restore


def came_from(request: Any) -> tuple[str, str]:
    """The path and the query of the page an htmx request says it was sent
    from (HX-Current-URL): ("", "") when it names none, or when what it names
    is no page's address (the header is the browser's word: `urlsplit`
    refuses e.g. "http://[x", and takes "not a url" for a path; a page's
    path starts with "/")."""
    current = getattr(getattr(request, "htmx", None), "current_url", None)
    if not current:
        return "", ""
    try:
        parts = urlsplit(current)
    except ValueError:
        return "", ""
    if not parts.path.startswith("/"):
        return "", ""
    return parts.path, parts.query


def is_boost_safe(match: ResolverMatch | Callable[..., Any]) -> bool:
    """A page htmx may swap in by boosted navigation: our UIPage views
    (unless they say otherwise), the dashboard, and change lists whose admin
    sets ui_boost. Anything else (change forms, Unfold pages with widget
    media): a full load. Unknown: not safe."""
    func = getattr(match, "func", match)
    view_class = getattr(func, "view_class", None)
    if view_class is not None:
        return bool(getattr(view_class, "boost_safe", False))
    name = getattr(func, "__name__", "")
    if name == "index":
        return True
    # Django's ModelAdmin.get_urls() marks each of its views with model_admin.
    model_admin = getattr(func, "model_admin", None)
    if model_admin is not None and name == "changelist_view":
        return bool(getattr(model_admin, "ui_boost", False))
    return bool(getattr(func, "ui_boost_safe", False))


def is_speculation(request: HttpRequest) -> bool:
    """A prefetch or prerender the browser made on its own (speculation
    rules), not a navigation the person asked for."""
    purpose = request.headers.get("Sec-Purpose") or request.headers.get("Purpose") or ""
    return purpose.strip().lower().startswith("prefetch")


def is_plain_page(func: Any) -> bool:
    """A view whose GET only shows a page: our UIPages, Django's index,
    lists, record pages and history, and views marked ui_boost_safe."""
    from superapp.apps.admin_portal.ui.views import UIPageMixin  # noqa: PLC0415

    view_class = getattr(func, "view_class", None)
    if view_class is not None:
        return isinstance(view_class, type) and issubclass(view_class, UIPageMixin)
    if getattr(func, "__name__", "") in PLAIN_ADMIN_VIEWS:
        return True
    return bool(getattr(func, "ui_boost_safe", False))


def _first_template_name(names: Any) -> str | None:
    if isinstance(names, str):
        return names
    if isinstance(names, list | tuple):
        return next((name for name in names if isinstance(name, str)), None)
    return None


def use_partial(request: HttpRequest, response: TemplateResponse) -> TemplateResponse:
    """A fragment request gets only the partial its target names, when the
    page's template defines one. The middleware does this before rendering;
    a view that renders its response itself calls it first."""
    htmx: HtmxDetails | None = getattr(request, "htmx", None)
    if htmx is None or not (htmx.partial and htmx.target):
        return response
    name = _first_template_name(response.template_name)
    if name is None or "#" in name:
        return response
    partial = f"{name}#{htmx.target}"
    try:
        get_template(partial)
    except TemplateDoesNotExist:
        return response
    response.template_name = partial
    response.ui_partial = True  # type: ignore[attr-defined]
    return response


def _load_fully() -> HttpResponse:
    """The answer to a Back (history restore) htmx can't swap in: outside
    2xx and 3xx, so htmx reports `htmx:historyCacheMissLoadError` and
    motion.js loads the page fully."""
    return HttpResponse(status=409, headers={"Cache-Control": "no-store"})


def add_trigger(response: HttpResponse, event: str, detail: dict[str, Any]) -> None:
    """One more event for the page in `HX-Trigger`, beside what the answer names already."""
    named = response.get("HX-Trigger", "").strip()
    events: dict[str, Any] = {}
    if named.startswith("{"):
        try:
            events = dict(json.loads(named))
        except ValueError:
            events = {}
    else:  # plain names, comma separated
        events = {name.strip(): None for name in named.split(",") if name.strip()}
    events[event] = detail
    response["HX-Trigger"] = json.dumps(events)


def _confirmed(request: HttpRequest, response: HttpResponse) -> HttpResponse:
    """The answer of a request that confirmed with the second factor inside
    itself tells the page the window's seconds (REAUTH_NOW)."""
    left = REAUTH_NOW(request) if REAUTH_NOW else 0
    if left > 0:
        add_trigger(response, CONFIRMED_EVENT, {"left": left})
    return response


class HtmxMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request.htmx = HtmxDetails.from_headers(request.headers)  # type: ignore[attr-defined]
        expired = self._idle(request)
        if expired is not None:
            return expired
        response = self.get_response(request)
        if response.get("Content-Type", "").startswith("text/html"):
            patch_vary_headers(response, VARY)
        htmx: HtmxDetails = request.htmx  # type: ignore[attr-defined]
        if not htmx.request:
            return response
        if htmx.history_restore and response.status_code in REDIRECTS:
            # Back can't follow a redirect (htmx ignores the headers of its
            # answer): an error makes the page load fully (motion.js).
            return _load_fully()
        if response.status_code in REDIRECTS and response.has_header("Location"):
            return _confirmed(request, self._redirect(request, response["Location"]))
        if htmx.partial and getattr(response, "ui_partial", False):
            self._toasts(request, response)
        return _confirmed(request, response)

    def process_view(
        self, request: HttpRequest, view_func: Any, view_args: Any, view_kwargs: Any
    ) -> HttpResponse | None:
        if request.method in {"GET", "HEAD"} and is_speculation(request) and not is_plain_page(view_func):
            # Never run an action because the pointer rested on its link.
            return HttpResponse(status=503, headers={"Cache-Control": "no-store"})
        htmx: HtmxDetails = request.htmx  # type: ignore[attr-defined]
        if htmx.history_restore and request.method == "GET" and not is_boost_safe(view_func):
            # Back to a page that can't be swapped in (its scripts load with
            # the page: reports' charts, the playbook editor, Unfold's forms).
            return _load_fully()
        if htmx.boosted and request.method == "GET" and not is_boost_safe(view_func):
            dialog = REAUTH_DIALOG(request, None) if REAUTH_DIALOG else None
            if dialog is not None:
                return dialog
            return HttpResponse(status=204, headers={"HX-Redirect": request.get_full_path()})
        return None

    def process_template_response(self, request: HttpRequest, response: TemplateResponse) -> TemplateResponse:
        return use_partial(request, response)

    @staticmethod
    def _idle(request: HttpRequest) -> HttpResponse | None:
        """Live polls don't count as activity: a poll after more than the
        idle time since the last other request ends the session (as if it
        had expired) and sends the page to the sign-in page."""
        user = getattr(request, "user", None)
        session = getattr(request, "session", None)
        if session is None or user is None or not user.is_authenticated:
            return None
        now = time.time()
        last = session.get(ACTIVE_AT)
        if not isinstance(last, int | float):
            session[ACTIVE_AT] = now
            return None
        if request.headers.get("X-UI-Live") != "1":
            # At most once a minute: a session saved on every request is a database write per page.
            if now - last > ACTIVE_EVERY:
                session[ACTIVE_AT] = now
            return None
        if now - last <= int(settings.SESSION_COOKIE_AGE):
            return None
        session.flush()
        login = str(resolve_url(settings.LOGIN_URL))
        page, query = came_from(request)
        back = page + (f"?{query}" if query else "")
        if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
            login = f"{login}?{urlencode({'next': back})}"
        return HttpResponse(status=200, headers={"HX-Redirect": login})

    @staticmethod
    def _redirect(request: HttpRequest, location: str) -> HttpResponse:
        dialog = REAUTH_DIALOG(request, location) if REAUTH_DIALOG else None
        if dialog is not None:
            return dialog
        path = urlsplit(location).path
        login_url = str(settings.LOGIN_URL)
        login = str(reverse(login_url)) if ":" in login_url else login_url
        if path.startswith((login, str(reverse("admin:login")), "/accounts/")):
            # The sign-in page: a full load, and back to the page the person
            # was on (not to the fragment's URL) once signed in. Never back to
            # the page the redirect leads to: "load this page, then come back
            # to it" loaded it again and again, `next` inside `next`.
            page, query = came_from(request)
            back = page + (f"?{query}" if query else "")
            if page != path and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
                location = f"{path}?{urlencode({'next': back})}"
            return HttpResponse(status=200, headers={"HX-Redirect": location})
        # Another site (a redirect a view made on purpose): a full load, never
        # an htmx swap (selfRequestsOnly would drop it silently).
        if urlsplit(location).netloc not in {"", request.get_host()}:
            return HttpResponse(status=200, headers={"HX-Redirect": location})
        # Back to the page it came from (a card saved, a form posted): load
        # that page again into the same element (its partial, by its id).
        htmx_now: HtmxDetails = request.htmx  # type: ignore[attr-defined]
        if htmx_now.target and came_from(request)[0] == path:
            target = f"#{htmx_now.target}"
            return HttpResponse(
                status=200,
                headers={
                    "HX-Location": json.dumps(
                        {"path": location, "target": target, "select": target, "swap": "outerHTML"}
                    )
                },
            )
        try:
            safe = is_boost_safe(resolve(path))
        except Resolver404:
            safe = False
        if safe:
            return HttpResponse(
                status=200,
                headers={
                    "HX-Location": json.dumps(
                        {
                            "path": location,
                            "target": "#main-content",
                            "select": "#main-content",
                            "swap": "outerHTML",
                        }
                    )
                },
            )
        return HttpResponse(status=200, headers={"HX-Redirect": location})

    @staticmethod
    def _toasts(request: HttpRequest, response: HttpResponse) -> None:
        """Messages into the toast region, out of band (after rendering)."""

        def append(rendered: HttpResponse) -> HttpResponse:
            stored = list(get_messages(request))
            if stored:
                oob = render_to_string("ui/shell/toasts_oob.html", {"messages": stored}, request=request)
                rendered.content = rendered.content + oob.encode()
            return rendered

        if hasattr(response, "add_post_render_callback") and not getattr(response, "is_rendered", True):
            response.add_post_render_callback(append)
        else:
            append(response)


def fragment_of(
    page: Callable[..., str],
) -> Callable[[Callable[..., HttpResponse]], Callable[..., HttpResponse]]:
    """A view that answers only a piece of a page (a dialog's body, a guide's
    layer, the palette's results): opened as a page of its own (a link opened
    in a new tab, a reload, a typed URL), it sends the person to the page
    that shows that piece (`page(request, *args, **kwargs)`, e.g. the Help
    page with ?guide=<id>) instead of answering a bare fragment."""

    def wrap(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
        @wraps(view)
        def guarded(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            if request.method == "GET" and request.headers.get("HX-Request") != "true":
                return HttpResponseRedirect(page(request, *args, **kwargs))
            return view(request, *args, **kwargs)

        return guarded

    return wrap
