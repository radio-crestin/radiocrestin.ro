import logging
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, logout
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect
from django.urls import Resolver404, resolve, reverse
from django.utils.translation import gettext as _

from . import second_factor
from .second_factor import SETUP_SESSION_KEY, has_second_factor, second_factor_required
from .sessions import ACTIVITY_SESSION_KEY, STARTED_SESSION_KEY, absolute_seconds, idle_seconds

logger = logging.getLogger(__name__)


# Set on the request by TokenAuthenticationMiddleware, and only when a backend found the token's account.
TOKEN_AUTHENTICATED = "superapp_token_authenticated"


def is_token_request(request) -> bool:
    """The request is the account of its ``Authorization: Token`` header, which a backend found
    (TokenAuthenticationMiddleware): it carries no browser session to hold, limit or ask the directory about. The
    header alone is not enough: a token no backend knows leaves the request anonymous and every session check runs."""
    return getattr(request, TOKEN_AUTHENTICATED, False) is True


def run_as(request, user) -> None:
    """``user`` is the request's account for sync and async code alike (Django's ``request.auser`` would otherwise
    still load the session's account)."""

    async def auser():
        return user

    request.user = user
    request.auser = auser


class TokenAuthenticationMiddleware:
    """``Authorization: Token ...``: the account a backend finds for the token (``authenticate(token=...)``) is the
    request's user. A request with that header never runs as the session's account: when no backend knows the token it
    goes on as nobody (AnonymousUser; another layer, an API framework's own token check, may still sign it in), so the
    second-factor hold, the session limits and the directory recheck can't be stepped around with a made-up token.

    A directory account's token answers to the directory as its sessions do (directory/live.py ``token_refusal``):
    refused with 401, and its account isn't the request's, while the directory says no or directory sign-in is off;
    503 with ``Retry-After: 1`` while another request of the account asks the directory and it hasn't answered about
    the account yet."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from .directory import live

        token = request.headers.get("Authorization", "")
        if not token.startswith("Token "):
            return self.get_response(request)
        user = authenticate(request=request, token=token)
        if user is None:
            run_as(request, AnonymousUser())
            return self.get_response(request)
        refusal = live.token_refusal(request, user)
        if refusal is not None:
            run_as(request, AnonymousUser())
            return token_refused(refusal)
        run_as(request, user)
        setattr(request, TOKEN_AUTHENTICATED, True)
        return self.get_response(request)


def token_refused(refusal) -> JsonResponse:
    if refusal.retry:
        response = JsonResponse({"detail": refusal.why}, status=503)
        response["Retry-After"] = "1"
        return response
    response = JsonResponse({"detail": refusal.why}, status=401)
    response["WWW-Authenticate"] = "Token"
    return response


class SecondFactorSetupMiddleware:
    """Holds a sign-in on the second-factor setup until the account has an authenticator app or a passkey.

    Only sessions marked at an allauth sign-in are held (second_factor.mark_setup_needed). While held, the account
    pages under allauth (setup, sign-out, password, sessions), static files and SUPERAPP_MFA_SETUP_EXEMPT_PATHS
    open; any other page redirects to the setup (GET/HEAD) or is refused with 403 (other methods, so a held session
    can't post to the admin either). The first page a held GET was headed for is remembered for "Continue"
    (second_factor.remember_next) unless the sign-in's own next already was.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self._hold(request) or self.get_response(request)

    def _hold(self, request):
        session = getattr(request, "session", None)
        held = session.get(SETUP_SESSION_KEY) if session is not None else None
        if not held or held == second_factor.SETUP_DONE or is_token_request(request):
            return None
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        if not second_factor_required(user):
            session.pop(SETUP_SESSION_KEY, None)
            return None
        if has_second_factor(user):
            # Done; kept so the recovery codes made with the first factor open without a second password.
            session[SETUP_SESSION_KEY] = second_factor.SETUP_DONE
            return None
        if self._open_while_held(request.path_info):
            return None
        if request.method in ("GET", "HEAD"):
            if self._is_page_visit(request):
                # Where the sign-in was headed when its form had no next (a social sign-in, LOGIN_REDIRECT_URL):
                # "Continue" goes there once the factor is set up.
                second_factor.remember_next(request, request.get_full_path())
            messages.warning(
                request,
                _("Your account needs a second factor: set up an authenticator app or a passkey to continue."),
                fail_silently=True,
            )
            return redirect(reverse("mfa_index"))
        return HttpResponseForbidden(_("Set up a second factor first."), content_type="text/plain; charset=utf-8")

    @staticmethod
    def _is_page_visit(request) -> bool:
        """A page the browser opens, not a script's or htmx's request nor an image or a stylesheet."""
        if request.headers.get("HX-Request") or request.headers.get("X-Requested-With"):
            return False
        return request.headers.get("Sec-Fetch-Dest", "document") == "document"

    @staticmethod
    def _open_while_held(path: str) -> bool:
        exempt = [settings.STATIC_URL or "", getattr(settings, "MEDIA_URL", "") or ""]
        exempt += list(getattr(settings, "SUPERAPP_MFA_SETUP_EXEMPT_PATHS", []))
        if any(prefix and prefix != "/" and path.startswith(prefix) for prefix in exempt):
            return True
        try:
            match = resolve(path)
        except Resolver404:
            return False
        # allauth's own pages: the setup itself, reauthentication, sign-out, password, email, sessions.
        return match.func.__module__.startswith("allauth.") or match.func.__module__ == __package__ + ".views"


class SessionLimitsMiddleware:
    """Signs a session out after SUPERAPP_SESSION_IDLE_SECONDS without a request or SUPERAPP_SESSION_ABSOLUTE_SECONDS
    after its sign-in, however active (sessions.py). The request then goes on as anonymous, so a page that needs a
    signed-in user sends the person to the sign-in page, which says why.
    """

    # The last request is written back at most this often, not on every request.
    ACTIVITY_RESOLUTION = 60

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        session = getattr(request, "session", None)
        if session is not None and user is not None and not is_token_request(request) and user.is_authenticated:
            self._check(request, session)
        return self.get_response(request)

    def _check(self, request, session):
        now = int(time.time())
        started = session.get(STARTED_SESSION_KEY)
        last = session.get(ACTIVITY_SESSION_KEY)
        absolute, idle = absolute_seconds(), idle_seconds()
        expired = None
        if absolute and isinstance(started, int) and now - started >= absolute:
            expired = "absolute"
        elif idle and isinstance(last, int) and now - last >= idle:
            expired = "idle"
        if expired:
            user_pk = request.user.pk
            logout(request)
            logger.info("Session of user=%s ended: %s timeout", user_pk, expired)
            messages.info(request, _("Your session has expired. Please sign in again."), fail_silently=True)
            return
        if not isinstance(started, int):
            session[STARTED_SESSION_KEY] = now  # a session from before the limits counts from now
        if not isinstance(last, int) or now - last >= self.ACTIVITY_RESOLUTION:
            session[ACTIVITY_SESSION_KEY] = now


class DirectoryCheckMiddleware:
    """Asks the directory again about a signed-in directory account every few minutes (directory/live.py): a "no"
    signs it out. After the response, ends a session the directory refused during a confirmation (live.finish).

    Installed whether directory sign-in is on or off (settings.py): off, it signs out every directory account at its
    next request, and one that signed in during a request once that request is done. Nothing happens for local
    accounts."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from .directory import live

        user = getattr(request, "user", None)
        if user is not None and not is_token_request(request) and getattr(user, "source", "") == "directory":
            refused = live.recheck(request)
            if refused is not None:
                return refused
        response = self.get_response(request)
        live.finish(request)
        return response
