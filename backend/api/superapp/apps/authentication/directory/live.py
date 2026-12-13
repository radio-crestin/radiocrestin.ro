"""The directory stays the authority for a directory account after its sign-in. One question (standing.standing,
with the service account) for every moment that needs it:

- a sign-in without the directory password (a passkey, a code by email, a social account: allauth's ``pre_login``,
  ``login_refusal``): only an account already pinned to its directory object, and only on "ok";
- the session, again every ``RECHECK`` seconds (``recheck``, from ``DirectoryCheckMiddleware``);
- an API token's request, at most every ``RECHECK`` seconds per account, kept in the cache as a token has no session
  (``token_refusal``, from ``TokenAuthenticationMiddleware``): a "no" refuses its requests until asked again, and
  while another of its requests asks, only a last "ok" lets one through;
- a confirmation before a dangerous admin action (``step_up``, from step_up.require).

"ok" brings the role the directory gives now. A "no" ends the session (the sign-in page says why); a directory that
can't be asked keeps the session (asked again after ``RETRY``) but refuses a sign-in without the password and a
confirmation. Only accounts that are already signed in or whose passkey verified are asked, never a typed email.

While the project has directory sign-in off (``SUPERAPP_DIRECTORY_SIGN_IN``, config.sign_in_on) the answer is "off"
for every directory account, at once and without asking: every sign-in and API token request is refused, and every
session ends at its next request (whatever ``RECHECK`` says), audited like an "off" from a disabled connection. The directory backend
(so its sessions stay readable) and DirectoryCheckMiddleware stay installed for that (settings.py).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Final

from django.contrib import messages
from django.contrib.auth import SESSION_KEY, logout
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext as _

from .. import audit
from .backend import VERIFIED, other_object
from .config import sign_in_on

logger = logging.getLogger(__name__)

RECHECK: Final = 300
RETRY: Final = 60
CHECKED_AT: Final = "superapp_directory_checked_at"  # in the session
CHECKING: Final = "superapp_directory_checking_%s"  # one check of an account at a time
CHECKING_SECONDS: Final = 30
# An API token's account, kept in the cache as a token has no session: the answer for RECHECK seconds ("" to go on, or
# why not), the directory's last answer for longer, and one token check of the account at a time.
TOKEN_CHECKED: Final = "superapp_directory_token_checked_%s"
TOKEN_LAST: Final = "superapp_directory_token_last_%s"
TOKEN_LAST_SECONDS: Final = 3600
TOKEN_CHECKING: Final = "superapp_directory_token_checking_%s"
DOWN: Final = "superapp_directory_down"  # "the directory can't be asked", for RETRY, for every account
ENDING: Final = "_superapp_directory_ending"
NOT_ASKED: Final = frozenset({"unreachable", "unreadable", "not_set_up"})
DIRECTORY_DOWN: Final = frozenset({"unreachable", "not_set_up"})
OTHER_OBJECT: Final = "other_object"
NOT_PINNED: Final = "not_pinned"
OFF: Final = "off"


@dataclass(frozen=True)
class TokenRefusal:
    why: str
    retry: bool = False  # another request of the account asks the directory now: try again in a moment


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str = ""

    @property
    def not_asked(self) -> bool:
        return self.reason in NOT_ASKED


def is_directory(user) -> bool:
    return bool(getattr(user, "is_authenticated", False)) and getattr(user, "source", "") == "directory"


def _version() -> str:
    from .config import row

    found = row()
    return str(getattr(found, "changed_at", "") or "")


def _down() -> str:
    kept = cache.get(DOWN)
    if isinstance(kept, dict) and kept.get("version") == _version():
        return str(kept.get("reason") or "")
    return ""


def _no(user, request, purpose: str, reason: str) -> Verdict:
    audit.record(
        "auth.directory_check",
        request=request,
        actor=user,
        obj=user,
        result=audit.DENIED,
        details={"reason": reason, "purpose": purpose},
    )
    return Verdict(ok=False, reason=reason)


def ask(user, request, *, purpose: str, pinned: bool = False) -> Verdict:
    """The directory's answer for this account now (``purpose``: sign_in, session, step_up). ``pinned``: the account
    must be pinned to its directory object already."""
    from .standing import standing

    if not sign_in_on():
        return _no(user, request, purpose, OFF)  # before any cached "can't be asked", which would keep a session
    if pinned and not user.directory_object_id:
        return _no(user, request, purpose, NOT_PINNED)
    reason = _down()
    found = None
    if not reason:
        found = standing(user.email)
        reason = "" if found.ok else found.reason
        if reason in DIRECTORY_DOWN:
            cache.set(DOWN, {"reason": reason, "version": _version()}, RETRY)
    if reason:
        if reason in NOT_ASKED and purpose in ("session", "token"):
            return Verdict(ok=False, reason=reason)  # not audited: a down directory would write one per minute
        return _no(user, request, purpose, reason)
    if other_object(user.directory_object_id, found.object_id):
        audit.record(
            "auth.directory_other_object",
            request=request,
            actor=user,
            obj=user,
            result=audit.DENIED,
            details={"pinned": user.directory_object_id, "found": found.object_id, "purpose": purpose},
        )
        return Verdict(ok=False, reason=OTHER_OBJECT)
    if found.role != user.role:
        audit.record(
            "auth.directory_role_changed",
            request=request,
            actor=user,
            obj=user,
            details={"from": user.role, "to": found.role, "purpose": purpose},
        )
        user.role = found.role
        # Only these: the account was read before the directory answered, so a full save could write back what an
        # administrator changed meanwhile.
        user.save(update_fields=["role", "is_staff"])
    return Verdict(ok=True)


def words(verdict: Verdict) -> str:
    if verdict.reason == NOT_PINNED:
        return _("Sign in once with your directory password; after that this way of signing in works again.")
    if verdict.reason == OTHER_OBJECT:
        return _(
            "This directory account is a different one than the one this account belongs to. Ask an administrator."
        )
    if verdict.reason in (OFF, "not_set_up"):
        return _("Directory sign-in is off, so this account can't sign in. Ask an administrator.")
    if verdict.reason == "unreachable":
        return _("The directory can't be asked right now, so this account can't sign in this way. Try again later.")
    return _(
        "The directory no longer lets this account sign in (it is disabled, expired, locked or gone there, or in no "
        "group that may sign in). Ask an administrator."
    )


def signed_in(request, user) -> None:
    if is_directory(user) and hasattr(request, "session"):
        request.session[CHECKED_AT] = time.time()


def login_refusal(request, user) -> str | None:
    """allauth's pre_login: why this directory account may not sign in now, or None. A password the directory just
    checked in this request needs no second question."""
    if getattr(user, "source", "") != "directory":
        return None
    if getattr(request, VERIFIED, None) == user.pk and sign_in_on():
        signed_in(request, user)
        return None
    verdict = ask(user, request, purpose="sign_in", pinned=True)
    if verdict.ok:
        request.session[CHECKED_AT] = time.time()
        return None
    try:
        # A refusal counts as a failed sign-in, so a passkey holder can't make the server ask the directory without
        # limit.
        from allauth.core import ratelimit

        ratelimit.consume(request, action="login_failed", key=f"directory-user-{user.pk}")
    except Exception:  # noqa: BLE001, S110 - allauth's limit is a bonus here
        pass
    return words(verdict)


def recheck(request) -> HttpResponse | None:
    """A signed-in directory account's request (DirectoryCheckMiddleware): None to go on, else the response that
    signed it out. Off (``SUPERAPP_DIRECTORY_SIGN_IN``), every request of the account signs it out."""
    user = getattr(request, "user", None)
    session = getattr(request, "session", None)
    if session is None or not is_directory(user):
        return None
    verdict = _asked_again(request, user, session) if sign_in_on() else ask(user, request, purpose="session")
    if verdict is None:
        return None
    _end(request, verdict)
    if request.headers.get("HX-Request") == "true":
        response = HttpResponse("")
        response["HX-Redirect"] = reverse("account_login")
        return response
    return HttpResponseRedirect(reverse("account_login"))


def _asked_again(request, user, session) -> Verdict | None:
    """The directory's "no" once ``RECHECK`` seconds have passed since it last said "ok"; None otherwise (not due,
    another request of the account asks now, "ok", or the directory can't be asked)."""
    checked = session.get(CHECKED_AT)
    now = time.time()
    if isinstance(checked, int | float) and 0 <= now - checked < RECHECK:
        return None
    verdict = _ask_once(request, user, purpose="session", lock=CHECKING % user.pk)
    if verdict is None:
        return None
    if verdict.ok:
        session[CHECKED_AT] = now
        return None
    if verdict.not_asked:
        session[CHECKED_AT] = now - RECHECK + RETRY
        return None
    return verdict


def _ask_once(request, user, *, purpose: str, lock: str) -> Verdict | None:
    """``ask``, unless another request holding ``lock`` asks now (None)."""
    if not cache.add(lock, 1, CHECKING_SECONDS) and cache.get(lock) is not None:
        return None
    try:
        return ask(user, request, purpose=purpose)
    finally:
        cache.delete(lock)


def token_refusal(request, user) -> TokenRefusal | None:
    """An API token's request of a directory account (TokenAuthenticationMiddleware): None to go on, else why not.

    On, the directory is asked as for a session, at most every ``RECHECK`` seconds per account: a "no" refuses the
    account's token requests until it is asked again. While another token request of the account asks, its last answer
    (of the last ``TOKEN_LAST_SECONDS``) stands, and without one the request is to be tried again in a moment. A
    directory that can't be asked keeps the last answer too, and without one lets the requests through, asked again
    after ``RETRY``. Off, every one is refused, also right after a kept "ok"."""
    if not is_directory(user):
        return None
    key = TOKEN_CHECKED % user.pk
    kept = cache.get(key)
    off = not sign_in_on()
    if kept is not None and (kept or not off):
        return TokenRefusal(kept) if kept else None
    if off:
        verdict = ask(user, request, purpose="token")
    else:
        verdict = _ask_once(request, user, purpose="token", lock=TOKEN_CHECKING % user.pk)
    if verdict is None:
        return _last_token_answer(user, busy=True)
    if verdict.not_asked:
        refusal = _last_token_answer(user)
        cache.set(key, refusal.why if refusal else "", RETRY)
        return refusal
    answer = "" if verdict.ok else words(verdict)
    cache.set(key, answer, RECHECK)
    cache.set(TOKEN_LAST % user.pk, answer, TOKEN_LAST_SECONDS)
    return TokenRefusal(answer) if answer else None


def _last_token_answer(user, *, busy: bool = False) -> TokenRefusal | None:
    """The directory's last answer about the account's token: None for "ok", or its refusal. Without one: a busy
    check asks to try again; a directory that can't be asked lets it through."""
    last = cache.get(TOKEN_LAST % user.pk)
    if last:
        return TokenRefusal(last)
    if last is None and busy:
        return TokenRefusal(_("The directory is being asked about this account. Try again in a moment."), retry=True)
    return None


def _end(request, verdict: Verdict) -> None:
    message = _("You were signed out: %(why)s") % {"why": words(verdict)}
    logout(request)
    messages.error(request, message, fail_silently=True)


def step_up(request) -> str | None:
    """Before a confirmed dangerous action: None to go on, else why not. A "no" also ends the session once the page
    is done (``finish``); a directory that can't be asked only refuses the action."""
    user = getattr(request, "user", None)
    if not is_directory(user):
        return None
    verdict = ask(user, request, purpose="step_up")
    if verdict.ok:
        request.session[CHECKED_AT] = time.time()
        return None
    if verdict.not_asked:
        return _("The directory can't be asked right now, so this can't be confirmed. Try again later.")
    message = _("You were signed out: %(why)s") % {"why": words(verdict)}
    setattr(request, ENDING, message)
    return message


def finish(request) -> None:
    """After the response (DirectoryCheckMiddleware): ends the session a confirmation's "no" asked to end
    (``step_up``); off (``SUPERAPP_DIRECTORY_SIGN_IN``), also the session of a directory account that signed in
    during this request, whatever the way."""
    message = getattr(request, ENDING, None)
    if message:
        delattr(request, ENDING)
        logout(request)
        messages.error(request, message, fail_silently=True)
        return
    user = getattr(request, "user", None)
    if not sign_in_on() and is_directory(user) and _in_session(request, user):
        _end(request, ask(user, request, purpose="session"))


def _in_session(request, user) -> bool:
    """``user`` is the session's account (not an API token's, which has no session to end)."""
    session = getattr(request, "session", None)
    return session is not None and session.get(SESSION_KEY) == str(user.pk)


def forget(user) -> int:
    """An administrator's "Forget directory object": the account's next directory password sign-in pins it to the
    object that signs in then. Its passkeys go (a passkey of the old person would otherwise sign in as the new object)
    and its sessions end (a new unusable password changes the session hash). Returns the passkeys removed."""
    from allauth.mfa.models import Authenticator

    removed, _details = Authenticator.objects.filter(user=user, type=Authenticator.Type.WEBAUTHN).delete()
    user.directory_object_id = ""
    user.set_unusable_password()
    user.save(update_fields=["directory_object_id", "password"])
    return removed
