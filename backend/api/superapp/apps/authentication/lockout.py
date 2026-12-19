"""Account lockout with exponential backoff.

``SUPERAPP_LOCKOUT_FAILURES`` (5) failed sign-ins in a row (a wrong password or a wrong second-factor code, each
within ``SUPERAPP_LOCKOUT_MINUTES`` of the previous one) lock the account for ``SUPERAPP_LOCKOUT_MINUTES`` (15). Each
further lock in a row doubles the time, up to ``SUPERAPP_LOCKOUT_MAX_MINUTES`` (1440): with a 6-digit code that is a
handful of guesses a day instead of hundreds. From the ``SUPERAPP_LOCKOUT_ALERT_AFTER`` (3) th lock in a row an alert
is logged at ERROR on ``superapp.authentication.security`` and mailed to ``ADMINS`` (none: no mail); every lock is logged at WARNING and sent as ``account_locked``.

A successful sign-in (after the second factor) clears the count and the streak; so does an admin's unlock (admin
action or ``manage.py unlock_account``). A day without a failure ends the streak too. ``SUPERAPP_LOCKOUT_FAILURES =
0`` turns the lockout off.

A lock refuses new sign-ins with a password and the second-factor step; live sessions go on (anyone who knows an
email can cause a lock, so it must not sign the real person out). Emails without an account are counted and locked
the same way. The state is in the database (``SignInLockout``), never only in the cache.

allauth's own rate limits stay on top: per address (IPv6 grouped by /64, ``ALLAUTH_RATE_LIMIT_IPV6_PREFIX``) and per
email. Nothing here refuses a sign-in because a cache is busy or full.
"""

import hashlib
import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import mail_admins
from django.db import IntegrityError, transaction
from django.dispatch import Signal
from django.utils import timezone
from django.utils.translation import gettext, ngettext

security_logger = logging.getLogger("superapp.authentication.security")

# Sent when an account (or an email without one) is locked. Arguments: request, user (or None), minutes, locks.
account_locked = Signal()
# Sent from the SUPERAPP_LOCKOUT_ALERT_AFTER-th lock in a row. Same arguments.
repeated_lock_alert = Signal()


def max_failures() -> int:
    return int(getattr(settings, "SUPERAPP_LOCKOUT_FAILURES", 5))


def enabled() -> bool:
    return max_failures() > 0


def base_period() -> timedelta:
    return timedelta(minutes=float(getattr(settings, "SUPERAPP_LOCKOUT_MINUTES", 15)))


def max_period() -> timedelta:
    return max(timedelta(minutes=float(getattr(settings, "SUPERAPP_LOCKOUT_MAX_MINUTES", 1440))), base_period())


def alert_after() -> int:
    return int(getattr(settings, "SUPERAPP_LOCKOUT_ALERT_AFTER", 3))


def lock_period(locks: int) -> timedelta:
    """How long the ``locks``-th lock in a row lasts: the base time, doubled for each earlier lock, capped."""
    return min(base_period() * (2 ** max(locks - 1, 0)), max_period())


def find_user(email: str):
    from django.contrib.auth import get_user_model

    if not email:
        return None
    return get_user_model().objects.filter(email__iexact=email.strip()).first()


def key_for(user=None, email: str = "") -> str:
    if user is not None:
        return f"user:{user.pk}"
    return "email:" + hashlib.sha256(email.strip().lower().encode()).hexdigest()


def locked_until(user=None, email: str = ""):
    """When the lock of this account (or email without one) ends, or None."""
    from .models import SignInLockout

    if not enabled():
        return None
    until = SignInLockout.objects.filter(key=key_for(user, email)).values_list("locked_until", flat=True).first()
    return until if until is not None and until > timezone.now() else None


def lock_message(until) -> str:
    minutes = max(1, int((until - timezone.now()).total_seconds() // 60) + 1)
    return ngettext(
        "Too many failed sign-ins: this account is locked for %(minutes)d more minute. "
        "Try again later or ask an administrator to unlock it.",
        "Too many failed sign-ins: this account is locked for %(minutes)d more minutes. "
        "Try again later or ask an administrator to unlock it.",
        minutes,
    ) % {"minutes": minutes}


def raise_if_locked(user=None, email: str = "") -> None:
    from django import forms

    until = locked_until(user, email)
    if until is not None:
        raise forms.ValidationError(lock_message(until), code="locked")


def failed(request, *, user=None, email: str = "", reason: str) -> None:
    """Count one failed sign-in; lock when there are too many in a row."""
    from .models import SignInLockout

    if not enabled():
        return
    key = key_for(user, email)
    now = timezone.now()
    try:
        row, created = SignInLockout.objects.get_or_create(key=key, defaults={"user": user})
    except IntegrityError:  # created meanwhile by a parallel request
        row, created = SignInLockout.objects.get(key=key), False
    if created and user is None:
        _forget_stale_addresses(now)
    with transaction.atomic():
        row = SignInLockout.objects.select_for_update().get(pk=row.pk)
        if row.last_failure_at is not None and now - row.last_failure_at >= max_period():
            row.locks = 0  # a day (the longest lock) without a failure ends the streak
        recent = row.last_failure_at is not None and now - row.last_failure_at < base_period()
        row.failures = row.failures + 1 if recent else 1
        row.last_failure_at = now
        locked = row.failures >= max_failures()
        if locked:
            row.locks += 1
            row.failures = 0
            row.locked_until = now + lock_period(row.locks)
        row.save()
    who = f"user={user.pk}" if user is not None else "an email without an account"
    security_logger.info("Failed sign-in (%s) for %s, %d in a row", reason, who, row.failures)
    if locked:
        _locked(request, row, user, who)


def _locked(request, row, user, who: str) -> None:
    minutes = int((row.locked_until - row.last_failure_at).total_seconds() // 60) or 1
    security_logger.warning("Sign-in locked for %s: %d minutes (lock %d in a row)", who, minutes, row.locks)
    details = {"request": request, "user": user, "minutes": minutes, "locks": row.locks}
    account_locked.send(sender=type(row), **details)
    if row.locks >= alert_after() > 0:
        security_logger.error(
            "Repeated sign-in locks for %s: lock %d in a row, now %d minutes. Someone may be guessing its "
            "password or second-factor code.",
            who,
            row.locks,
            minutes,
        )
        repeated_lock_alert.send(sender=type(row), **details)
        mail_admins(
            gettext("Repeated sign-in locks"),
            gettext("Sign-in for %(who)s was locked %(locks)d times in a row; the current lock lasts %(minutes)d minutes.")
            % {"who": who, "locks": row.locks, "minutes": minutes},
            fail_silently=True,
        )


def _forget_stale_addresses(now) -> None:
    """Rows of emails without an account, long unlocked and without failures, are no longer needed."""
    from django.db.models import Q

    from .models import SignInLockout

    SignInLockout.objects.filter(user__isnull=True, last_failure_at__lt=now - 2 * max_period()).filter(
        Q(locked_until__isnull=True) | Q(locked_until__lt=now)
    ).delete()


def succeeded(user) -> None:
    """A complete sign-in: the count and the streak start again."""
    from .models import SignInLockout

    SignInLockout.objects.filter(key=key_for(user)).update(failures=0, locks=0, locked_until=None)


def unlock(user) -> bool:
    """An admin's unlock. True when the account was locked."""
    from .models import SignInLockout

    was_locked = locked_until(user) is not None
    SignInLockout.objects.filter(key=key_for(user)).update(failures=0, locks=0, locked_until=None)
    if was_locked:
        security_logger.warning("Sign-in unlocked for user=%s by an administrator", user.pk)
    return was_locked
