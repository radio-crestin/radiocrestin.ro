from allauth.account.adapter import DefaultAccountAdapter
from allauth.core import context
from allauth.mfa.adapter import DefaultMFAAdapter
from django.conf import settings
from django.utils.translation import gettext_lazy as _

from . import lockout
from .second_factor import SECOND_FACTOR_TYPES, fresh_sign_in_for_setup, second_factor_required


def is_signup_open() -> bool:
    """Self sign-up is closed unless the project sets SUPERAPP_ACCOUNT_SIGNUP_OPEN = True."""
    return bool(getattr(settings, "SUPERAPP_ACCOUNT_SIGNUP_OPEN", False))


def _credential_email(credentials) -> str:
    return str(credentials.get("email") or credentials.get("username") or "")


class SuperAppAccountAdapter(DefaultAccountAdapter):
    """allauth adapter used by default (ACCOUNT_ADAPTER).

    - Sign-up (/accounts/signup/, and social or SMS logins that would create an account) is closed unless
      SUPERAPP_ACCOUNT_SIGNUP_OPEN is True. Existing users sign in as before.
    - Users created through sign-up never get staff or superuser status, whatever the field defaults are:
      an admin grants access to the admin site explicitly.
    - A sign-in held on the second-factor setup adds its first factor without typing the password again
      (second_factor.fresh_sign_in_for_setup).
    - Failed password sign-ins count towards the account lockout, and a locked account (or email without one)
      is refused before its password is checked (lockout.py).
    - A directory account signing in without its directory password asks the directory first (directory/live.py).
    - A changed or set password comes back to Personal details for whoever may open it (profile_links.py).

    Projects with their own adapter should subclass this one to keep these rules.
    """

    def is_open_for_signup(self, request):
        return is_signup_open()

    def new_user(self, request):
        # Used by the account sign-up form and, through the social adapter, by social and SMS sign-ups.
        user = super().new_user(request)
        user.is_staff = False
        user.is_superuser = False
        return user

    def pre_authenticate(self, request, **credentials):
        super().pre_authenticate(request, **credentials)  # allauth's per-address and per-email limits
        email = _credential_email(credentials)
        lockout.raise_if_locked(lockout.find_user(email), email)

    def authentication_failed(self, request, **credentials):
        super().authentication_failed(request, **credentials)
        email = _credential_email(credentials)
        lockout.failed(request, user=lockout.find_user(email), email=email, reason="password")

    def pre_login(self, request, user, **kwargs):
        """A directory account signing in without its directory password (a passkey, a code, a social account) asks
        the directory first (directory/live.py); a password the directory just checked needs no second question."""
        response = super().pre_login(request, user, **kwargs)
        if response is not None:
            return response
        from django.contrib import messages
        from django.shortcuts import redirect
        from django.urls import reverse

        from .directory import live

        refusal = live.login_refusal(request, user)
        if refusal is None:
            return None
        from allauth.account.internal.stagekit import clear_login

        clear_login(request)
        messages.error(request, refusal, fail_silently=True)
        return redirect(reverse("account_login"))

    def get_password_change_redirect_url(self, request):
        from .profile_links import profile_url

        return profile_url(request, "sign-in") or super().get_password_change_redirect_url(request)

    def is_reauthentication_required(self, *, app: str, **kwargs) -> bool:
        required = super().is_reauthentication_required(app=app, **kwargs)
        if required and app == "allauth.mfa" and fresh_sign_in_for_setup(context.request):
            return False
        return required


class SuperAppMFAAdapter(DefaultMFAAdapter):
    """allauth.mfa adapter used by default (MFA_ADAPTER).

    An account that must have a second factor (second_factor.second_factor_required) can't remove its last
    authenticator app or passkey: it adds another one first. Recovery codes can only be regenerated.

    Second-factor secrets (the TOTP key, the recovery-code seed) are stored the way allauth stores them, in
    ``mfa_authenticator.data`` without encryption (``encrypt``/``decrypt`` are allauth's no-ops). allauth's hooks
    get the text only, not the account, so a project that encrypts them here can't bind the key to the user.
    """

    error_messages = {
        **DefaultMFAAdapter.error_messages,
        "cannot_delete_authenticator": _(
            "Your account needs a second factor: add another authenticator app or passkey before removing this one."
        ),
    }

    def can_delete_authenticator(self, authenticator) -> bool:
        from allauth.mfa.models import Authenticator

        if authenticator.type not in SECOND_FACTOR_TYPES:
            return super().can_delete_authenticator(authenticator)
        if not second_factor_required(authenticator.user):
            return super().can_delete_authenticator(authenticator)
        others = Authenticator.objects.filter(user_id=authenticator.user_id, type__in=SECOND_FACTOR_TYPES).exclude(
            pk=authenticator.pk
        )
        return others.exists()
