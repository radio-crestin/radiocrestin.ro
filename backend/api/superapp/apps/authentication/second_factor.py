"""Second factor with allauth.mfa: who must have one, and holding a fresh sign-in until it is set up.

Staff and superusers must have an authenticator app (TOTP) or a passkey, unless the project sets
``SUPERAPP_SECOND_FACTOR_REQUIRED = False``: then the second factor is each account's choice. Recovery codes are a
backup, never the only factor.

Nobody is locked out by the requirement: a staff user without a second factor signs in as before, and the sign-in
is then held on the setup page (``SecondFactorSetupMiddleware``) until one is added. Sessions that existed before
the requirement, and sign-ins that do not go through allauth (``force_login`` in tests, a project's own backend that
calls ``login()``), are not held; only allauth's ``user_logged_in`` marks a session.

Where the held sign-in was headed is remembered (``remember_next``): the setup and the recovery codes page end with
a "Continue" that goes there (``continue_url``), or to the page after a sign-in when it is not a page of this site.

The default method (``default_kind``) is the one the sign-in's second step offers first: the authenticator app, unless
the account made its passkeys the default (Personal details, ``make_default``: a mark in the authenticators' data,
next to totp_once's). A preference only: every method the account has still works.
"""

import time

# The kinds that answer allauth's second step at sign-in. Recovery codes only stand in for them.
SECOND_FACTOR_TYPES = ("totp", "webauthn")

# Set on a session whose sign-in needs the second-factor setup first; SETUP_DONE once the factor exists.
SETUP_SESSION_KEY = "superapp_second_factor_setup"
SETUP_DONE = "done"
# Where a held sign-in was headed (its ``next``, or the first page the hold redirected), for "Continue".
NEXT_SESSION_KEY = "superapp_second_factor_next"


def second_factor_required(user) -> bool:
    """Staff and superusers need a second factor, unless the project sets SUPERAPP_SECOND_FACTOR_REQUIRED = False."""
    from django.conf import settings

    if not getattr(settings, "SUPERAPP_SECOND_FACTOR_REQUIRED", True):
        return False
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return bool(user.is_staff or user.is_superuser)


def has_second_factor(user) -> bool:
    """The account has an authenticator app or a passkey (recovery codes alone don't count)."""
    from allauth.mfa.models import Authenticator

    if user is None or user.pk is None:
        return False
    return Authenticator.objects.filter(user_id=user.pk, type__in=SECOND_FACTOR_TYPES).exists()


DEFAULT_MARK = "superapp_default"


def kinds_of(user) -> set[str]:
    """The second-factor kinds the account has ("totp", "webauthn")."""
    from allauth.mfa.models import Authenticator

    if user is None or user.pk is None:
        return set()
    found = Authenticator.objects.filter(user_id=user.pk, type__in=SECOND_FACTOR_TYPES)
    return set(found.values_list("type", flat=True))


def default_kind(user) -> str:
    """The kind the second step offers first: the marked one while the account has it, else the authenticator app,
    else passkeys ("" without a second factor)."""
    from allauth.mfa.models import Authenticator

    kinds = kinds_of(user)
    marked = Authenticator.objects.filter(user_id=user.pk, type__in=kinds, **{f"data__{DEFAULT_MARK}": True})
    found = marked.values_list("type", flat=True).first()
    if found:
        return found
    return next((kind for kind in SECOND_FACTOR_TYPES if kind in kinds), "")


def make_default(user, kind) -> bool:
    """Mark ``kind`` as the account's default method; False when it has no authenticator of that kind."""
    from allauth.mfa.models import Authenticator
    from django.db import transaction

    if kind not in kinds_of(user):
        return False
    with transaction.atomic():
        for authenticator in Authenticator.objects.select_for_update().filter(
            user_id=user.pk, type__in=SECOND_FACTOR_TYPES
        ):
            chosen = authenticator.type == kind
            if bool(authenticator.data.get(DEFAULT_MARK)) != chosen:
                authenticator.data = {**authenticator.data, DEFAULT_MARK: chosen}
                authenticator.save(update_fields=["data"])
    return True


def mark_setup_needed(request, user) -> None:
    """After an allauth sign-in: hold the session on the setup page when the account still needs a factor."""
    session = getattr(request, "session", None)
    if session is None:
        return
    session.pop(NEXT_SESSION_KEY, None)
    if second_factor_required(user) and not has_second_factor(user):
        session[SETUP_SESSION_KEY] = True
        remember_next(request, _sign_in_next(request))
    else:
        session.pop(SETUP_SESSION_KEY, None)


def _sign_in_next(request) -> str:
    """The sign-in form's ``next`` (allauth's redirect field), posted or in the address."""
    from django.contrib.auth import REDIRECT_FIELD_NAME

    return request.POST.get(REDIRECT_FIELD_NAME) or request.GET.get(REDIRECT_FIELD_NAME) or ""


def is_safe_next(request, url) -> bool:
    """A page of this site (same host, and https when the request is), never another site or scheme."""
    if not url or not isinstance(url, str):
        return False
    from django.utils.http import url_has_allowed_host_and_scheme

    return url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}, require_https=request.is_secure())


def remember_next(request, url) -> None:
    """Keep where the held sign-in was headed, once: the first safe one wins."""
    session = getattr(request, "session", None)
    if session is None or session.get(NEXT_SESSION_KEY) or not is_safe_next(request, url):
        return
    session[NEXT_SESSION_KEY] = url


def continue_url(request, pop=False) -> str:
    """Where "Continue" goes after the setup: the held sign-in's ``next`` when it is a page of this site, else the
    page after a sign-in (allauth's adapter, ``LOGIN_REDIRECT_URL``; the admin index with admin-portal). Outside a
    held sign-in (codes viewed or made again from Personal details), back to Personal details for whoever may open
    it."""
    from allauth.account.adapter import get_adapter

    from .profile_links import profile_url

    session = getattr(request, "session", None)
    url = session.get(NEXT_SESSION_KEY) if session is not None else None
    if pop and session is not None:
        session.pop(NEXT_SESSION_KEY, None)
    if is_safe_next(request, url):
        return url
    return profile_url(request, "two-step") or get_adapter(request).get_login_redirect_url(request)


def fresh_sign_in_for_setup(request) -> bool:
    """A session held for the setup, within allauth's reauthentication window of its sign-in.

    allauth asks for the password again before a second factor is added (and before the recovery codes it makes
    with the first one are shown), and only an explicit reauthentication counts, not the sign-in itself: a staff
    user held on the setup right after signing in would type the password twice. For a session that was held, the
    sign-in counts, only within ACCOUNT_REAUTHENTICATION_TIMEOUT of it.
    """
    from allauth.account import app_settings as account_settings
    from allauth.account.internal.flows.login import get_authentication_records

    session = getattr(request, "session", None)
    user = getattr(request, "user", None)
    if session is None or user is None or not session.get(SETUP_SESSION_KEY) or not user.is_authenticated:
        return False
    records = get_authentication_records(request, user)
    if not records or not isinstance(records[-1].get("at"), int | float):
        return False
    return time.time() - records[-1]["at"] < account_settings.REAUTHENTICATION_TIMEOUT
