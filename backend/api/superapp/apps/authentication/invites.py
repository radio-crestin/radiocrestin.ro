"""Invites: a one-time link that lets a user choose their password.

- ``issue`` mails a link (``/accounts/invite/<token>/``) valid for ``SUPERAPP_INVITE_DAYS`` (7). Only the token's
  SHA-256 is stored; a new invite cancels the user's older ones.
- The link is bound to the address it was sent to: it works only while the account still has that email and is
  active, and changing the email or the active state cancels pending invites (signals.py).
- The token is used once: opening the link shows a "Continue" button (mail scanners that open links don't use it
  up); continuing swaps the token for a session value, replaces its stored hash so the token itself no longer
  works, and redirects to ``/accounts/invite/``. A token seen in an access log or a Referer opens nothing then.
- While an invite is pending, nobody sets the account's password or resets its second factor from the admin
  (privileged.py): the invite is how that person chooses their password.

Staff then set up their second factor at the first sign-in (second_factor.py).
"""

import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

SESSION_KEY = "superapp_invite"


def invite_days() -> float:
    return float(getattr(settings, "SUPERAPP_INVITE_DAYS", 7))


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def pending_invite(user):
    from .models import Invite

    if user is None or user.pk is None:
        return None
    return Invite.objects.pending().filter(user_id=user.pk).first()


def cancel_pending(user, reason: str = "") -> int:
    from .models import Invite

    cancelled = Invite.objects.pending().filter(user_id=user.pk).update(cancelled_at=timezone.now())
    if cancelled:
        logger.info("Cancelled %d pending invite(s) of user=%s: %s", cancelled, user.pk, reason or "replaced")
    return cancelled


def issue(user, *, request, created_by=None):
    """Create an invite for ``user`` and mail its link. Raises ValueError for inactive users or without email."""
    from allauth.account.adapter import get_adapter
    from allauth.core import context

    from .models import Invite

    if not user.is_active:
        raise ValueError("inactive user")
    if not user.email:
        raise ValueError("user without an email address")
    token = secrets.token_urlsafe(32)
    with transaction.atomic():
        cancel_pending(user, reason="replaced by a new invite")
        invite = Invite.objects.create(
            user=user,
            email=user.email,
            token_hash=hash_token(token),
            expires_at=timezone.now() + timedelta(days=invite_days()),
            created_by=created_by if created_by is not None and created_by.is_authenticated else None,
        )
    url = request.build_absolute_uri(reverse("superapp_invite_accept", args=[token]))
    try:
        with context.request_context(request):  # allauth's mailer reads the site from the current request
            get_adapter(request).send_mail(
                "account/email/superapp_invite",
                user.email,
                {"user": user, "invite_url": url, "expires_at": invite.expires_at},
            )
    except Exception:
        # Nobody got the link: the invite must not block setting a password (privileged.py).
        Invite.objects.filter(pk=invite.pk).update(cancelled_at=timezone.now())
        raise
    logger.info("Invite sent to user=%s", user.pk)
    return invite


def valid(invite) -> bool:
    """Pending, and the account still has the address it was sent to and is active."""
    if invite is None or not invite.is_pending:
        return False
    user = invite.user
    return bool(user.is_active and user.email and user.email.strip().lower() == invite.email.strip().lower())


def find_by_token(token: str):
    from .models import Invite

    invite = Invite.objects.select_related("user").filter(token_hash=hash_token(token)).first()
    return invite if valid(invite) else None


def claim(invite, token: str) -> bool:
    """The first "Continue": the token stops working, the session holds the invite from here on."""
    from .models import Invite

    return bool(
        Invite.objects.pending()
        .filter(pk=invite.pk, token_hash=hash_token(token))
        .update(token_hash=hash_token(secrets.token_urlsafe(32)))
    )


def find_by_id(invite_id):
    from .models import Invite

    if not isinstance(invite_id, int):
        return None
    invite = Invite.objects.select_related("user").filter(pk=invite_id).first()
    return invite if valid(invite) else None


def accept(invite, form) -> bool:
    """Set the password from a valid SetPasswordForm and use the invite up. False if it stopped being valid."""
    from allauth.account.models import EmailAddress

    from .models import Invite

    with transaction.atomic():
        locked = Invite.objects.select_for_update().select_related("user").filter(pk=invite.pk).first()
        if not valid(locked):
            return False
        user = form.save()
        locked.used_at = timezone.now()
        locked.save(update_fields=["used_at"])
        # The person opened a link mailed to this address: it is verified.
        user.email_verified = user.email_verified or timezone.now()
        user.save(update_fields=["email_verified"])
        address = EmailAddress.objects.filter(user=user, email__iexact=user.email).first()
        if address is None:
            EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=True)
        elif not address.verified:
            address.verified = True
            address.save(update_fields=["verified"])
    logger.info("Invite used by user=%s", user.pk)
    return True
