"""Step-up: confirm with the second factor again before dangerous account actions in the admin.

Setting a password, resetting a second factor, removing one, sending an invite and unlocking a sign-in need a
confirmation with the second factor (authenticator app code, recovery code or passkey) within the last
``SUPERAPP_STEP_UP_SECONDS`` (300; ``0`` turns step-up off). The sign-in's own second factor counts while it is that
fresh. An account without a second factor confirms with allauth's reauthentication (its password).

Without one, the admin is sent to allauth's confirmation page (``mfa_reauthenticate``, or the passkey page for an
account with passkeys only) and comes back to the page it was on; an action is run again by hand. Nothing of the
refused request is kept on the server (allauth's own decorator would store a POST, passwords included, in the
session; with signed cookie sessions that is the browser's cookie).
"""

import time
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _

from .second_factor import has_second_factor


def window_seconds() -> int:
    return int(getattr(settings, "SUPERAPP_STEP_UP_SECONDS", 300) or 0)


def confirmed(request) -> bool:
    """The user confirmed with the second factor (or, without one, by reauthentication) within the window."""
    from allauth.account import app_settings as account_settings
    from allauth.account.internal.flows.login import get_authentication_records

    seconds = window_seconds()
    if not seconds:
        return True
    user = request.user
    methods = {"mfa"} if has_second_factor(user) else set(account_settings.REAUTHENTICATION_METHODS)
    now = time.time()
    return any(
        record.get("method") in methods
        and isinstance(record.get("at"), int | float)
        and 0 <= now - record["at"] < seconds
        for record in get_authentication_records(request, user)
    )


def confirmation_url(request, next_url: str) -> str:
    from allauth.mfa.models import Authenticator

    user = request.user
    if has_second_factor(user):
        types = set(Authenticator.objects.filter(user_id=user.pk).values_list("type", flat=True))
        if types & {Authenticator.Type.TOTP, Authenticator.Type.RECOVERY_CODES}:
            url = reverse("mfa_reauthenticate")
        else:
            url = reverse("mfa_reauthenticate_webauthn")
    else:
        url = reverse("account_reauthenticate")
    return f"{url}?{urlencode({'next': next_url})}"


def require(request, next_url: str | None = None):
    """None when confirmed; otherwise a redirect to the confirmation, which leads back to ``next_url``. A directory
    account's confirmation also asks the directory (directory/live.py): a "no" refuses the action and ends the
    session, a directory that can't be asked refuses the action."""
    if confirmed(request):
        from .directory import live

        refusal = live.step_up(request)
        if refusal is None:
            return None
        messages.error(request, refusal, fail_silently=True)
        return redirect(reverse("admin:index"))
    if request.method in ("GET", "HEAD"):
        message = _("Confirm it's you with your second factor to open this page.")
    else:
        message = _("Confirm it's you with your second factor, then repeat the action.")
    messages.info(request, message, fail_silently=True)
    return redirect(confirmation_url(request, next_url or request.get_full_path()))
