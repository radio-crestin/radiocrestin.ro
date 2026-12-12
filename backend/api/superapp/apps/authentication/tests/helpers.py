"""Shared helpers for the authentication tests: users, a TOTP authenticator and its codes."""

import time

from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import TOTP, format_hotp_value, generate_totp_secret, hotp_value
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse

from ..settings import DIRECTORY_SIGN_IN

User = get_user_model()
PASSWORD = "demo-password-for-tests"
# For tests of the second factor required of staff: on by default, a project may turn it off.
second_factor_required = override_settings(SUPERAPP_SECOND_FACTOR_REQUIRED=True)


def make_user(email="staff@example.com", **extra):
    user = User.objects.create_user(email, password=PASSWORD)
    for key, value in {"is_staff": True, **extra}.items():
        setattr(user, key, value)
    user.save()
    return user


def add_totp(user):
    """An authenticator app for ``user``; returns its secret."""
    secret = generate_totp_secret()
    TOTP.activate(user, secret)
    return secret


def totp_code(secret, offset=0):
    """The code of the current 30-second step (``offset`` steps later or earlier).

    Close to the end of a step it waits for the next one, so the code is still valid when the test posts it.
    """
    if 30 - time.time() % 30 < 3:
        time.sleep(3)
    return format_hotp_value(hotp_value(secret, int(time.time()) // 30 + offset))


def add_passkey_row(user, name="Test key"):
    """A passkey row as allauth stores it, for counting only (no real credential)."""
    return Authenticator.objects.create(user=user, type=Authenticator.Type.WEBAUTHN, data={"name": name})


def sign_in(client, user, password=PASSWORD):
    return client.post(reverse("account_login"), {"login": user.email, "password": password})


def wrong_code(secret):
    """A code that is not valid now (none of the steps around the current one)."""
    valid = {totp_code(secret, offset) for offset in (-1, 0, 1)}
    return next(code for code in ("000000", "111111", "222222", "333333") if code not in valid)


def save_session(client, session):
    """Store a changed ``client.session``; with signed cookie sessions the cookie holds the data itself."""
    session.save()
    client.cookies[settings.SESSION_COOKIE_NAME] = session.session_key


def mark_reauthenticated(client, user, method="password", at=None):
    """allauth's record of a reauthentication (now, or at ``at``), as its reauthenticate views store it."""
    session = client.session
    session["account_authentication_methods"] = [
        {"method": method, "at": time.time() if at is None else at, "reauthenticated": True}
    ]
    session["account_authentication_methods_user"] = str(user.pk)
    save_session(client, session)


def confirm_second_factor(client, user):
    """A step-up confirmation with the second factor just now (step_up.py)."""
    mark_reauthenticated(client, user, method="mfa")


def directory_sign_in_on():
    """The settings of a project that turned directory sign-in on (SUPERAPP_DIRECTORY_SIGN_IN); its backend and
    middleware are installed either way."""
    return {DIRECTORY_SIGN_IN: True}
