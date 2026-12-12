"""The account's security on admin-portal's Settings › Personal details (its settings_groups/profile.py API): this app's
sections, registered from ``apps.py`` when the portal has that API.

    Sign-in                 the email address (Manage: allauth's email page) and the password (Change, or Set when
                            the account has none; a directory account's are the directory's); replaces the portal's
                            read-only Sign-in
    Connected accounts      with allauth.socialaccount on: each connected account (Disconnect), each configured
                            provider not connected yet (Connect)
    Passkeys                the passkeys (WebAuthn), with Add passkey, Rename and Remove
    Two-step authentication the authenticator app and the passkeys as methods, the default one marked (Make default,
                            second_factor.py), Add authentication method, Remove the app; the recovery codes' line
                            (View codes, Generate new codes)
    Sessions                with allauth.usersessions: where the account is signed in (Sign out one, Sign out all
                            other sessions); without it (signed cookie sessions): the session limits and Sign out

Every change goes through the flow that already guards it: allauth's pages and views (their reauthentication), this
app's MFA adapter (an account that needs a second factor keeps its last one) and its views. The confirmations open in
the portal's dialog (profile_views.py) and post as pages to those views, so a reauthentication on the way comes back
and finishes the action. The account pages these sections show (/accounts/2fa/, the passkey list, /accounts/sessions/,
/accounts/3rdparty/) send whoever may open Personal details there (urls.py, profile_links.folded).
"""

from __future__ import annotations

from django.apps import apps
from django.conf import settings
from django.middleware.csrf import get_token
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, ngettext

from superapp.apps.admin_portal.settings_groups.profile import (
    ORDER,
    ProfileNote,
    ProfileRow,
    ProfileSection,
    ProfileTable,
    ProfileTableRow,
    register_profile_section,
    section_url,
)
from superapp.apps.admin_portal.ui.containers import opens
from superapp.apps.admin_portal.ui.pages import Action, MenuItem

from . import second_factor, sessions
from .profile_links import device_of

DOTS = "••••••••••"


def supported(kind: str) -> bool:
    return kind in getattr(settings, "MFA_SUPPORTED_TYPES", ())


def dialog(label, url, *, icon="", danger=False):
    """A menu item that opens ``url`` (a confirmation, profile_views.py) in the portal's small dialog."""
    return MenuItem(label, href=url, icon=icon, danger=danger, attrs=opens("dialog", "sm"))


def authenticators(user, kind):
    from allauth.mfa.models import Authenticator

    return list(Authenticator.objects.filter(user_id=user.pk, type=kind).order_by("created_at", "pk"))


def may_remove(authenticator) -> bool:
    from allauth.mfa.adapter import get_adapter

    return get_adapter().can_delete_authenticator(authenticator)


class SignInSection(ProfileSection):
    key = "sign-in"
    title = gettext_lazy("Sign-in")
    description = gettext_lazy("What you sign in with.")
    order = ORDER["sign-in"]

    def rows(self, request):
        user = request.user
        if user.is_directory_account:
            return [
                ProfileRow(_("Email"), user.email or "-", hint=_("Your directory's address.")),
                ProfileRow(_("Password"), _("Your directory's password"), muted=True,
                           hint=_("Change it where your organisation manages its accounts.")),
            ]  # fmt: skip
        return [self.email_row(user), self.password_row(user)]

    @staticmethod
    def email_row(user):
        from allauth.account.models import EmailAddress

        address = EmailAddress.objects.filter(user_id=user.pk, primary=True).first()
        email = address.email if address else user.email
        badge = None
        if address is not None:
            badge = ("ok", _("Verified")) if address.verified else ("warn", _("Unverified"))
        manage = Action(_("Manage"), href=reverse("account_email"))
        return ProfileRow(_("Email"), email or _("Not set"), muted=not email, badge=badge, action=manage)

    @staticmethod
    def password_row(user):
        if user.has_usable_password():
            change = Action(_("Change password"), href=reverse("account_change_password"))
            return ProfileRow(_("Password"), DOTS, action=change)
        set_one = Action(_("Set password"), href=reverse("account_set_password"))
        return ProfileRow(_("Password"), _("Not set"), muted=True, action=set_one)


class ConnectedAccountsSection(ProfileSection):
    key = "connected-accounts"
    title = gettext_lazy("Connected accounts")
    description = gettext_lazy("Accounts of other services you can sign in with.")
    order = ORDER["sign-in"] + 50

    def is_visible(self, request):
        if not apps.is_installed("allauth.socialaccount") or not getattr(settings, "SOCIALACCOUNT_ENABLED", True):
            return False
        return bool(self.accounts(request) or self.providers(request))

    @staticmethod
    def accounts(request):
        from allauth.socialaccount.models import SocialAccount

        return list(SocialAccount.objects.filter(user_id=request.user.pk).order_by("provider", "pk"))

    @staticmethod
    def providers(request):
        from allauth.socialaccount.adapter import get_adapter

        return get_adapter().list_providers(request)

    def rows(self, request):
        found = []
        connected = set()
        for account in self.accounts(request):
            connected.add(account.provider)
            provider = account.get_provider()
            disconnect = Action(
                _("Disconnect"),
                href=reverse("admin:authentication_profile_disconnect", args=[account.pk]),
                css="el-btn-dangerous",
                attrs=opens("dialog", "sm"),
            )
            found.append(ProfileRow(provider.name, account.get_provider_account().to_str(), action=disconnect))
        for provider in self.providers(request):
            if provider.id not in connected:
                connect = Action(_("Connect"), href=provider.get_login_url(request, process="connect"))
                found.append(ProfileRow(provider.name, _("Not connected"), muted=True, action=connect))
        return found


class PasskeysSection(ProfileSection):
    key = "passkeys"
    title = gettext_lazy("Passkeys")
    description = gettext_lazy("Confirm it's you with your fingerprint, face, screen lock or a security key.")
    order = ORDER["passkeys"]

    def is_visible(self, request):
        return supported("webauthn")

    def actions(self, request):
        return [Action(_("Add passkey"), href=reverse("mfa_add_webauthn"), icon="plus")]

    def table(self, request):
        rows = [self.row(passkey) for passkey in authenticators(request.user, "webauthn")]
        columns = [_("Name"), _("Type"), _("Date added"), _("Last used")]
        return ProfileTable(columns, rows, empty=_("No passkeys yet."))

    @staticmethod
    def row(passkey):
        from django.utils import formats, timezone

        def day(moment):
            return formats.date_format(timezone.localtime(moment), "DATE_FORMAT") if moment else _("Never")

        wrapped = passkey.wrap()
        kind = _("Passkey") if wrapped.is_passwordless else _("Security key")
        menu = [MenuItem(_("Rename"), href=reverse("mfa_edit_webauthn", args=[passkey.pk]), icon="edit")]
        if may_remove(passkey):
            remove = reverse("admin:authentication_profile_remove_passkey", args=[passkey.pk])
            menu.append(dialog(_("Remove"), remove, icon="trash", danger=True))
        return ProfileTableRow([wrapped.name, kind, day(passkey.created_at), day(passkey.last_used_at)],
                               label=wrapped.name, menu=menu)  # fmt: skip

    def note(self, request):
        return ProfileNote(_("A passkey stays on your device or security key; this site never sees your fingerprint "
                             "or face."))  # fmt: skip


class TwoStepSection(ProfileSection):
    key = "two-step"
    title = gettext_lazy("Two-step authentication")
    description = gettext_lazy("A second step after your password: a code from an authenticator app, or a passkey.")
    order = ORDER["two-step"]

    def is_visible(self, request):
        return supported("totp") or supported("webauthn")

    def actions(self, request):
        if not self.can_add(request.user):
            return []
        url = reverse("admin:authentication_profile_add_method")
        return [Action(_("Add authentication method"), href=url, icon="plus", attrs=opens("dialog"))]

    @staticmethod
    def can_add(user):
        return supported("webauthn") or (supported("totp") and not authenticators(user, "totp"))

    def table(self, request):
        user = request.user
        default = second_factor.default_kind(user)
        token = get_token(request)
        rows = []
        for app in authenticators(user, "totp")[:1]:
            rows.append(self.method_row(user, "totp", _("Authenticator app"), "-", app.created_at, default, token,
                                        remove=app))  # fmt: skip
        passkeys = authenticators(user, "webauthn")
        if passkeys:
            names = ", ".join(passkey.wrap().name for passkey in passkeys)
            rows.append(self.method_row(user, "webauthn", _("Passkey"), names, passkeys[0].created_at, default, token))
        columns = [_("Method"), _("Device"), _("Date added")]
        return ProfileTable(columns, rows, empty=_("No two-step methods yet."))

    @staticmethod
    def method_row(user, kind, method, device, added, default, token, remove=None):
        from django.utils import formats, timezone

        menu = []
        others = second_factor.kinds_of(user) - {kind}
        if kind != default and others:
            make_default = reverse("admin:authentication_profile_default_method", args=[kind])
            menu.append(MenuItem(_("Make default"), href=make_default, icon="check", post=True, token=token))
        if kind == "webauthn":
            menu.append(MenuItem(_("Manage passkeys"), href=section_url("passkeys"), icon="key"))
        if remove is not None and may_remove(remove):
            remove_app = reverse("admin:authentication_profile_remove_app")
            menu.append(dialog(_("Remove"), remove_app, icon="trash", danger=True))
        badges = [("neutral", _("Default"))] if kind == default else []
        added = formats.date_format(timezone.localtime(added), "DATE_FORMAT")
        return ProfileTableRow([method, device, added], label=method, badges=badges, menu=menu)

    def note(self, request):
        if not supported("recovery_codes") or not second_factor.kinds_of(request.user):
            return None
        codes = authenticators(request.user, "recovery_codes")
        generate = Action(_("Generate new codes"), href=reverse("mfa_generate_recovery_codes"))
        if not codes:
            return ProfileNote(_("No recovery codes yet: they sign you in when your other methods are not at hand."),
                               links=[Action(_("Generate codes"), href=reverse("mfa_generate_recovery_codes"))])
        left = len(codes[0].wrap().get_unused_codes())
        text = ngettext(
            "Recovery codes: %(count)d left, each signs you in once when your other methods are not at hand.",
            "Recovery codes: %(count)d left, each signs you in once when your other methods are not at hand.",
            left,
        ) % {"count": left}
        return ProfileNote(text, links=[Action(_("View codes"), href=reverse("mfa_view_recovery_codes")), generate])


class SessionsSection(ProfileSection):
    key = "sessions"
    title = gettext_lazy("Sessions")
    description = gettext_lazy("Places where you're signed in.")
    order = ORDER["sessions"]

    @staticmethod
    def tracked():
        return apps.is_installed("allauth.usersessions")

    def actions(self, request):
        if not self.tracked():
            return [Action(_("Sign out"), href=reverse("account_logout"), icon="out")]
        if len(self.sessions(request)) < 2:
            return []
        url = reverse("admin:authentication_profile_sign_out_others")
        return [Action(_("Sign out all other sessions"), href=url, attrs=opens("dialog", "sm"))]

    @staticmethod
    def sessions(request):
        from allauth.usersessions.models import UserSession

        found = UserSession.objects.purge_and_list(request.user)
        return sorted(found, key=lambda session: (not session.is_current(), -session.created_at.timestamp()))

    def table(self, request):
        if not self.tracked():
            return None
        from django.utils import formats, timezone

        def moment(value):
            return formats.date_format(timezone.localtime(value), "SHORT_DATETIME_FORMAT") if value else "-"

        rows = []
        for session in self.sessions(request):
            current = session.is_current()
            if current:
                menu = [MenuItem(_("Sign out"), href=reverse("account_logout"), icon="out")]
            else:
                url = reverse("admin:authentication_profile_sign_out_session", args=[session.pk])
                menu = [dialog(_("Sign out"), url, icon="out", danger=True)]
            device = device_of(session.user_agent)
            rows.append(ProfileTableRow(
                [device, session.ip or _("Unknown"), moment(session.created_at), moment(session.last_seen_at)],
                label=device, badges=[("ok", _("Current session"))] if current else [], menu=menu,
            ))  # fmt: skip
        columns = [_("Device"), _("IP address"), _("Signed in"), _("Last seen")]
        return ProfileTable(columns, rows, empty=_("No sessions are recorded for this account yet."))

    def rows(self, request):
        if self.tracked():
            return []
        idle, absolute = sessions.idle_seconds(), sessions.absolute_seconds()
        found = [ProfileRow(_("This browser"), _("Signed in"), badge=("ok", _("Current session")))]
        if idle:
            found.append(ProfileRow(_("Idle limit"), sessions.duration(idle),
                                    hint=_("Without activity, you're signed out.")))  # fmt: skip
        if absolute:
            found.append(ProfileRow(_("Longest session"), sessions.duration(absolute),
                                    hint=_("However active, you sign in again after this.")))  # fmt: skip
        return found

    def note(self, request):
        if self.tracked():
            return None
        user = request.user
        if user.is_directory_account or not user.has_usable_password():
            return ProfileNote(_("The server keeps no list of your other browsers."))
        return ProfileNote(_("The server keeps no list of your other browsers. Changing your password signs out all "
                             "of them."), links=[Action(_("Change password"), href=reverse("account_change_password"))])


SECTIONS = (SignInSection(), ConnectedAccountsSection(), PasskeysSection(), TwoStepSection(), SessionsSection())


def register() -> None:
    for section in SECTIONS:
        register_profile_section(section)
