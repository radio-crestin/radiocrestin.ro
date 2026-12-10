import contextlib
import logging
from typing import Any, ClassVar

from allauth.account.forms import ConfirmEmailVerificationCodeForm, ConfirmLoginCodeForm, RequestLoginCodeForm
from allauth.mfa.base.forms import AuthenticateForm
from allauth.mfa.webauthn.forms import (
    AddWebAuthnForm,
    AuthenticateWebAuthnForm,
    LoginWebAuthnForm,
    ReauthenticateWebAuthnForm,
    SignupWebAuthnForm,
)
from django import forms
from django.forms.fields import InvalidJSONInput
from django.utils.translation import gettext_lazy as _
from turnstile.fields import TurnstileField
from turnstile.widgets import TurnstileWidget

from . import lockout, passkey_read, passkey_tries

logger = logging.getLogger(__name__)


class HiddenLabelTurnstileWidget(TurnstileWidget):
    """Custom Turnstile widget that hides the label completely with CSS."""

    def __init__(self, attrs=None):
        super().__init__(attrs)
        self.attrs = attrs or {}
        # Add a class that we can target with CSS
        css_class = self.attrs.get("class", "")
        self.attrs["class"] = f"{css_class} hidden-label-captcha".strip()

    def render(self, name, value, attrs=None, renderer=None):
        output = super().render(name, value, attrs, renderer)
        # Add inline style to hide the label
        style = '<style>label[for="id_captcha"] {display: none !important;}</style>'
        return style + output


class TurnstailRequestLoginCodeForm(RequestLoginCodeForm):
    captcha = TurnstileField(label="", widget=HiddenLabelTurnstileWidget())


class TurnstailConfirmLoginCodeForm(ConfirmLoginCodeForm):
    captcha = TurnstileField(label="", widget=HiddenLabelTurnstileWidget())


class TurnstailConfirmEmailVerificationCodeForm(ConfirmEmailVerificationCodeForm):
    captcha = TurnstileField(label="", widget=HiddenLabelTurnstileWidget())


class LockAwareAuthenticateForm(AuthenticateForm):
    """allauth's second-factor step at sign-in, refused while the account is locked (MFA_FORMS["authenticate"]).

    Wrong codes count towards the lock through allauth's ``authentication_failed`` signal (signals.py), so someone
    who knows the password can't keep guessing codes once the account is locked.
    """

    def clean_code(self):
        lockout.raise_if_locked(self.user)
        return super().clean_code()


# Every form that takes a passkey answer READS it first (passkey_read.py: its shape by our own code, then fido2's
# parse), then lets allauth CHECK it (the ceremony begun, the challenge, the origin, the signature). What an answer no
# browser made breaks while it is read is refused like a wrong answer; a failed try is audited and counted against the
# address's limit (passkey_tries.py). MFA_FORMS points allauth at these forms (settings.py).


def _no_passkey() -> forms.ValidationError:
    """allauth's own refusal of a wrong answer: every refusal here reads the same."""
    from allauth.mfa.adapter import get_adapter

    return get_adapter().validation_error("incorrect_code")


def _too_many() -> forms.ValidationError:
    from allauth.account.adapter import get_adapter

    return get_adapter().validation_error("too_many_login_attempts")


class PasskeyAnswerField(forms.JSONField):
    """allauth's ``credential`` field with the size cap in front of its parse. Django's JSON field parses any length,
    lets the parser's RecursionError through, and parses the posted value again to write it back into the page: here
    an answer is parsed once and never written back (the page makes a new one for every try)."""

    widget = forms.HiddenInput
    read_as = "a passkey form"

    def to_python(self, value):
        if not isinstance(value, str) or value in self.empty_values:
            return super().to_python(value)
        try:
            return passkey_read.answer_json(value, self.read_as)
        except ValueError:
            raise _no_passkey() from None

    def bound_data(self, data, initial):
        return InvalidJSONInput("")


KEY_REFUSED = _(
    "This passkey's key is of a kind or size that can't be accepted here. Add a passkey from another place: your "
    "browser, a password manager or a security key."
)


@contextlib.contextmanager
def _answer_read(where: str):
    """allauth's forms let some of what a malformed answer breaks escape (a KeyError for ``{"id": "x"}``): an error page
    for whoever posts one, on the passkey sign-in without a session and before any limit. Refused here instead, with
    the kind of error in the log (nothing of the answer)."""
    try:
        yield
    except forms.ValidationError:
        raise
    except passkey_read.KeyRefusedError as exc:
        logger.warning("A new passkey's key was refused on %s: %s", where, exc)
        raise forms.ValidationError(KEY_REFUSED) from None
    except passkey_read.UNREADABLE as exc:
        logger.warning("A passkey answer could not be read (%s) on %s: refused", type(exc).__name__, where)
        raise _no_passkey() from None


@contextlib.contextmanager
def _answer_checked():
    """After the read nothing a stranger sends should break allauth's check. If one of the read's kinds of error comes
    up all the same, it is a fault (ours or a changed fido2), not a wrong answer: refused, and logged with its
    traceback so someone sees it. Anything else (the database, the cache) is raised."""
    try:
        yield
    except forms.ValidationError:
        raise
    except passkey_read.UNREADABLE:
        logger.exception("The check of a passkey answer broke after the answer was read: refused")
        raise _no_passkey() from None


NOTED = "_superapp_passkey_try_noted"  # on the request: its failed passkey try is counted


class PasskeyAnswerForm(forms.Form):
    """The ``credential`` field and failure accounting of every form that takes a passkey answer. ``READ_AS``: the form
    as the log names it; ``PLACE``: as the audit event does."""

    READ_AS: ClassVar[str] = "a passkey form"
    PLACE: ClassVar[str] = "a passkey form"
    credential = PasskeyAnswerField(required=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["credential"].read_as = self.READ_AS
        self._checked = False  # the form's own check was reached
        self._noted = False

    def _tried_by(self) -> Any:
        """The account of a sign-in already begun or of a signed-in session (allauth's forms' ``user``), else None."""
        return getattr(self, "user", None)

    def _tried(self, reason: str | None, *, counted: bool = False) -> None:
        """This try failed for ``reason`` (passkey_tries' words; None: no try to count). Once per form and request."""
        from allauth.core import context

        request = context.request
        if self._noted or getattr(request, NOTED, False):
            return
        self._noted = True
        if reason is None:
            return
        setattr(request, NOTED, True)
        if reason == passkey_tries.OVER_LIMIT:
            passkey_tries.over_limit(request, form=self.PLACE, user=self._tried_by())
        else:
            passkey_tries.failed(request, form=self.PLACE, reason=reason, user=self._tried_by(), counted=counted)

    def _refuse_over_limit(self) -> None:
        """Forms whose check allauth doesn't limit ask the address's limit before checking."""
        from allauth.core import context

        if not passkey_tries.has_tries(context.request):
            self._tried(passkey_tries.OVER_LIMIT)
            raise _too_many()

    def full_clean(self):
        super().full_clean()
        if self.is_bound and self.errors and not self._checked:
            self._tried(passkey_tries.UNREADABLE)  # the field refused it (over the cap, no JSON, none at all)


class _AddedPasskey(PasskeyAnswerForm):
    """A registration answer: read, the key's rules, then allauth's check."""

    def clean(self):
        cleaned = self.cleaned_data
        if "credential" not in cleaned:
            return super().clean()  # the field refused it: counted as unreadable by full_clean
        self._checked = True
        self._refuse_over_limit()
        try:
            with _answer_read(self.READ_AS):
                passkey_read.read_new(cleaned["credential"], passkey_read.offered_key_kinds())
        except forms.ValidationError as exc:
            refused = str(KEY_REFUSED) in exc.messages
            self._tried(passkey_tries.KEY_REFUSED if refused else passkey_tries.UNREADABLE)
            raise
        try:
            with _answer_checked():
                return super().clean()
        except forms.ValidationError:
            self._tried(passkey_tries.WRONG)
            raise


class AddPasskeyForm(_AddedPasskey, AddWebAuthnForm):
    """Adding a passkey on the account's security page (MFA_FORMS["add_webauthn"])."""

    READ_AS = PLACE = "adding a passkey"


class SignupPasskeyForm(_AddedPasskey, SignupWebAuthnForm):
    """Signing up with a passkey, when the project allows it (MFA_FORMS["signup_webauthn"])."""

    READ_AS = PLACE = "signing up with a passkey"


class _UsedPasskey(PasskeyAnswerForm):
    """An answer of a passkey that is used: read, then allauth's ``clean_credential``."""

    limited_by_allauth: ClassVar[bool] = True  # allauth consumes the limit before its check (a known account)

    def clean_credential(self):
        self._checked = True
        credential = self.cleaned_data["credential"]
        if not self.limited_by_allauth:
            self._refuse_over_limit()
        try:
            with _answer_read(self.READ_AS):
                passkey_read.read_use(credential)
        except forms.ValidationError:
            self._tried(passkey_tries.UNREADABLE)
            raise
        try:
            with _answer_checked():
                return super().clean_credential()
        except forms.ValidationError as exc:
            reason, counted = self._why(credential, exc)
            self._tried(reason, counted=counted)
            raise

    def _why(self, credential, refused: forms.ValidationError) -> tuple[str, bool]:
        """Why allauth's check refused this answer, and whether that check took the try of the limit already. Its order:
        the parse, the account (at the passkey sign-in: the one the answer names), the limit, fido2's check (whose
        "Unknown credential ID." allauth passes on as the refusal's cause)."""
        from allauth.mfa.webauthn.internal import auth

        if getattr(refused, "code", None) == "too_many_login_attempts":
            return passkey_tries.OVER_LIMIT, False
        try:
            named = auth.extract_user_from_response(credential)
        except forms.ValidationError:
            named = None
        user = self._tried_by() or named
        if user is None:
            return passkey_tries.UNKNOWN, False
        counted = self.limited_by_allauth
        cause = refused.__cause__
        if not (isinstance(cause, ValueError) and str(cause) == "Unknown credential ID."):
            return passkey_tries.WRONG, counted
        if named is not None and named.pk != user.pk:
            return passkey_tries.OTHER_ACCOUNT, counted
        return passkey_tries.UNKNOWN, counted


class AuthenticatePasskeyForm(_UsedPasskey, AuthenticateWebAuthnForm):
    """The second factor at sign-in, answered with a passkey (MFA_FORMS["authenticate_webauthn"])."""

    READ_AS = PLACE = "the second factor at sign-in"


class ReauthenticatePasskeyForm(_UsedPasskey, ReauthenticateWebAuthnForm):
    """Confirming it is you with a passkey (MFA_FORMS["reauthenticate_webauthn"])."""

    READ_AS = PLACE = "confirming with a passkey"


class LoginPasskeyForm(_UsedPasskey, LoginWebAuthnForm):
    """Signing in with a passkey alone, without a session (MFA_FORMS["login_webauthn"]). allauth limits nothing here
    (the account is whatever the answer names), so the address's limit is asked first and each failure takes a try."""

    READ_AS = PLACE = "signing in with a passkey"
    limited_by_allauth = False
