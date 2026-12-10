"""Sign-ins in the audit trail, from Django's own authentication signals.

``django.contrib.auth.login`` / ``logout`` / ``authenticate`` send them for every sign-in path that goes through Django:
the admin's login form, django-allauth (the authentication component), any custom view.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed

from .models import Category, Result
from .services import record


def signed_in(sender, request, user, **kwargs):
    record("auth.sign_in", category=Category.SIGN_IN, request=request, actor=user)


def signed_out(sender, request, user, **kwargs):
    if user is not None:
        record("auth.sign_out", category=Category.SIGN_IN, request=request, actor=user)


def sign_in_failed(sender, credentials, request=None, **kwargs):
    # Django has already replaced secret-looking values in credentials; only the name tried is kept.
    username_field = get_user_model().USERNAME_FIELD
    tried = credentials.get(username_field) or credentials.get("username") or credentials.get("email") or ""
    record(
        "auth.sign_in_failed",
        category=Category.SIGN_IN,
        request=request,
        actor_label=str(tried)[:254],
        result=Result.FAILED,
    )


def connect() -> None:
    user_logged_in.connect(signed_in, dispatch_uid="superapp_audit_signed_in")
    user_logged_out.connect(signed_out, dispatch_uid="superapp_audit_signed_out")
    user_login_failed.connect(sign_in_failed, dispatch_uid="superapp_audit_sign_in_failed")
