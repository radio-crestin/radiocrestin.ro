"""A failed passkey try is audited and counts against its address's limit.

allauth sends no "failed" signal for a passkey, and its passkey sign-in form takes answers without any limit. So every
form that takes an answer (forms.py) calls ``failed`` for each answer it refuses: the passkey sign-in, the second
factor after the password, the confirmation and adding a passkey.

- **Counted by address, never by account:** each failure takes one try of allauth's ``login_failed`` limit for the
  client's address, the same limit wrong passwords take (``ACCOUNT_RATE_LIMITS``). Where allauth's own check already
  took it (the second factor and the confirmation consume it before checking), it is not taken twice. Never the
  account lockout (lockout.py): anyone can name an account in a passkey answer (``userHandle``), so counting failures
  against the account would let anyone lock anyone out.
- **Refused before the check while over the limit:** the passkey sign-in and adding a passkey ask the limit first.
- **Audited** (admin-portal's audit trail, when installed): one ``auth.passkey_failed`` event per failed try with the
  form, the reason in words (never anything of the answer) and the address; the account only when the try came from
  a sign-in already begun or a signed-in session. While the address is over its limit, the first refused try in a
  window is written, the others are counted and the next event says how many (``over_limit``).
"""

from __future__ import annotations

from typing import Any, Final

from django.core.cache import cache

from . import audit

ACTION: Final = "auth.passkey_failed"
LIMIT: Final = "login_failed"

# Why a try failed, in words (the event's ``reason``).
UNREADABLE: Final = "an answer that could not be read"
WRONG: Final = "the answer did not check out"
UNKNOWN: Final = "a passkey that is not registered here"
OTHER_ACCOUNT: Final = "another account's passkey"
KEY_REFUSED: Final = "a key of a kind or size that is not accepted"
OVER_LIMIT: Final = "over the address's limit"


def address(request) -> str:
    try:
        from allauth.account.adapter import get_adapter

        return get_adapter(request).get_client_ip(request) or "unknown"
    except Exception:  # noqa: BLE001 - allauth refuses an address it can't trust; the try still counts
        return "unknown"


def _limit_key(request) -> str:
    return f"passkey:{address(request)}"


def _over_key(request) -> str:
    return f"superapp-passkey-over:{address(request)}"


def _window() -> int:
    """The limit's longest window in seconds."""
    from allauth.account import app_settings
    from allauth.core.internal.ratelimit import parse_rates

    rates = parse_rates(app_settings.RATE_LIMITS.get(LIMIT))
    return int(max((rate.duration for rate in rates), default=600))


def has_tries(request) -> bool:
    """Whether the address has a try left (nothing taken)."""
    from allauth.core import ratelimit

    return bool(ratelimit.consume(request, action=LIMIT, key=_limit_key(request), dry_run=True))


def take_try(request) -> bool:
    """One try of the address's limit; False when it had none left."""
    from allauth.core import ratelimit

    return bool(ratelimit.consume(request, action=LIMIT, key=_limit_key(request)))


def failed(request, *, form: str, reason: str, user: Any = None, counted: bool) -> None:
    """One failed passkey try. ``counted``: allauth's check took its try already. ``user``: the account of a sign-in
    already begun or of a signed-in session, else None."""
    if request is None:
        return
    if not counted and not take_try(request):
        over_limit(request, form=form, user=user)
        return
    details: dict[str, Any] = {"form": form, "reason": reason}
    if over := _taken_over(request):
        details["over_limit"] = over
    audit.record(ACTION, category="sign_in", request=request, actor=user, result=audit.FAILED, details=details)


def over_limit(request, *, form: str, user: Any = None) -> None:
    """A try refused because the address is over its limit: the first in a window is written, the rest counted."""
    if request is None:
        return
    window = _window()
    if cache.add(f"{_over_key(request)}:said", True, window):
        details: dict[str, Any] = {"form": form, "reason": OVER_LIMIT}
        if over := _taken_over(request):
            details["over_limit"] = over
        audit.record(ACTION, category="sign_in", request=request, actor=user, result=audit.DENIED, details=details)
        return
    key = _over_key(request)
    cache.set(key, int(cache.get(key) or 0) + 1, window * 6)


def _taken_over(request) -> int:
    """How many tries over the limit came from this address since its last event."""
    key = _over_key(request)
    count = int(cache.get(key) or 0)
    if count:
        cache.delete(key)
    return count
