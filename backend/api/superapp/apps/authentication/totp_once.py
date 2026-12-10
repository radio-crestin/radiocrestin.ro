"""A TOTP code works once (RFC 6238 section 5.2), whatever the cache holds.

allauth marks a used code in the cache (``cache.add``). That marker is gone when the cache loses it: a per-process
LocMemCache (several workers, each with its own), Django's DatabaseCache culling a third of its entries past
MAX_ENTRIES, a Redis that evicts. Each authenticator app therefore also keeps the time step of the last code it
accepted in ``Authenticator.data["last_step"]`` (row locked while checked) and refuses that step and every earlier
one, so a code that was used, or one older than it, never passes again. The code typed to set up the app counts as
used too (``remember_activation``, from allauth's ``authenticator_added`` signal).

Installed on allauth's TOTP class at start (apps.py), so every place that checks a code (sign-in, reauthentication)
gets it. allauth is pinned exactly; ``install`` stops the start with a sentence if the names it wraps are gone.
"""

import logging

from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

logger = logging.getLogger(__name__)

LAST_STEP = "last_step"  # stored in Authenticator.data


def matching_step(secret: str, code: str) -> int | None:
    """The time step (counter) whose code this is, within MFA_TOTP_TOLERANCE."""
    from allauth.core.internal.cryptokit import compare_user_code
    from allauth.mfa.totp.internal.auth import format_hotp_value, hotp_value, yield_hotp_counters_from_time

    for step in yield_hotp_counters_from_time():
        if compare_user_code(actual=code, expected=format_hotp_value(hotp_value(secret, step))):
            return int(step)
    return None


def take_step(authenticator, step: int) -> bool:
    """Record ``step`` as the authenticator's last accepted one; False when it (or a later one) was used already."""
    from allauth.mfa.models import Authenticator

    with transaction.atomic():
        row = Authenticator.objects.select_for_update().filter(pk=authenticator.pk).first()
        if row is None or not isinstance(row.data, dict):
            return False
        last = row.data.get(LAST_STEP)
        if isinstance(last, int) and step <= last:
            logger.info("TOTP code refused: step already used (authenticator=%s)", row.pk)
            return False
        data = {**row.data, LAST_STEP: step}
        # Only this key changes; update() sends no save signals.
        Authenticator.objects.filter(pk=row.pk).update(data=data)
    authenticator.data = data
    return True


def remember_activation(request, authenticator) -> None:
    """A new authenticator app: the code typed to set it up counts as used."""
    from allauth.mfa.utils import decrypt

    code = request.POST.get("code", "") if request is not None and request.method == "POST" else ""
    if not code or not isinstance(authenticator.data, dict) or "secret" not in authenticator.data:
        return
    step = matching_step(decrypt(authenticator.data["secret"]), code)
    if step is not None:
        take_step(authenticator, step)


def install() -> None:
    try:
        from allauth.mfa.totp.internal import auth
        from allauth.mfa.utils import decrypt

        original = auth.TOTP.validate_code
        is_insecure_bypass = auth._is_insecure_bypass
    except (ImportError, AttributeError) as exc:
        raise ImproperlyConfigured(
            f"authentication: allauth's TOTP check moved ({exc}); update totp_once.py for this allauth version."
        ) from exc
    if getattr(original, "_superapp_once", False):
        return

    def validate_code(self, code: str) -> bool:
        if is_insecure_bypass(code):
            return True
        step = matching_step(decrypt(self.instance.data["secret"]), code)
        # allauth's check and cache marker first, then the stored step: both must pass.
        return step is not None and bool(original(self, code)) and take_step(self.instance, step)

    validate_code._superapp_once = True
    auth.TOTP.validate_code = validate_code
