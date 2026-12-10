"""The directory stays the authority for a directory account after its sign-in. One question (standing.standing,
with the service account) for every moment that needs it:

- a sign-in without the directory password (a passkey, a code by email, a social account: allauth's ``pre_login``,
  ``login_refusal``): only an account already pinned to its directory object, and only on "ok";
- the session, again every ``RECHECK`` seconds (``recheck``, from ``DirectoryCheckMiddleware``);
- a confirmation before a dangerous admin action (``step_up``, from step_up.require).

"ok" brings the role the directory gives now. A "no" ends the session (the sign-in page says why); a directory that
can't be asked keeps the session (asked again after ``RETRY``) but refuses a sign-in without the password and a
confirmation. Only accounts that are already signed in or whose passkey verified are asked, never a typed email.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Final

from django.contrib import messages
from django.contrib.auth import logout
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext as _

from .. import audit
from .backend import VERIFIED, other_object

logger = logging.getLogger(__name__)

RECHECK: Final = 300
RETRY: Final = 60
CHECKED_AT: Final = "superapp_directory_checked_at"  # in the session
CHECKING: Final = "superapp_directory_checking_%s"  # one check of an account at a time
CHECKING_SECONDS: Final = 30
DOWN: Final = "superapp_directory_down"  # "the directory can't be asked", for RETRY, for every account
ENDING: Final = "_superapp_directory_ending"
NOT_ASKED: Final = frozenset({"unreachable", "unreadable", "not_set_up"})
DIRECTORY_DOWN: Final = frozenset({"unreachable", "not_set_up"})
OTHER_OBJECT: Final = "other_object"
NOT_PINNED: Final = "not_pinned"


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
        if reason in NOT_ASKED and purpose == "session":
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
    if verdict.reason in ("off", "not_set_up"):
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
    if getattr(request, VERIFIED, None) == user.pk:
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
    user = getattr(request, "user", None)
    session = getattr(request, "session", None)
    if session is None or not is_directory(user):
        return None
    checked = session.get(CHECKED_AT)
    now = time.time()
    if isinstance(checked, int | float) and 0 <= now - checked < RECHECK:
        return None
    lock = CHECKING % user.pk
    if not cache.add(lock, 1, CHECKING_SECONDS) and cache.get(lock) is not None:
        return None  # another request of this account asks now
    try:
        verdict = ask(user, request, purpose="session")
    finally:
        cache.delete(lock)
    if verdict.ok:
        session[CHECKED_AT] = now
        return None
    if verdict.not_asked:
        session[CHECKED_AT] = now - RECHECK + RETRY
        return None
    message = _("You were signed out: %(why)s") % {"why": words(verdict)}
    logout(request)
    messages.error(request, message, fail_silently=True)
    if request.headers.get("HX-Request") == "true":
        response = HttpResponse("")
        response["HX-Redirect"] = reverse("account_login")
        return response
    return HttpResponseRedirect(reverse("account_login"))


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
    message = getattr(request, ENDING, None)
    if message:
        delattr(request, ENDING)
        logout(request)
        messages.error(request, message, fail_silently=True)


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
