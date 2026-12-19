"""The account's security on admin-portal's Settings › Personal details (its settings_groups/profile.py API), as
Stripe's page: this app's rows in the portal's User section and its own sections, registered from ``apps.py`` when the
portal has that API.

    User (the portal's)     this app's Password (Change password, or Set password when the account has none) and
                            Email (Change email: allauth's email page) rows in the places of the portal's read-only
                            ones (extend_profile_section); their changes are buttons in User's "Edit" dialog. A
                            directory account's are the directory's.
    <Provider> account      with allauth.socialaccount on: a section per connected account ("Google account": its
                            picture or initials, name and email; "Disconnect Google account", filled red), and one per
                            configured provider not connected yet ("Connect Google account")
    Passkeys                what they are, "+ Add passkey" and a line of help; the passkeys themselves are rows of
                            Two-step authentication
    Two-step authentication a row per method: the authenticator app and each passkey or security key (Method, Device,
                            Date added, which sorts), the default marked; per row Rename, Remove and Make default
                            (second_factor.py); Add authentication method; the recovery codes' line (View codes,
                            Generate new codes)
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
    ProfileColumn,
    ProfileNote,
    ProfileRow,
    ProfileSection,
    ProfileTable,
    ProfileTableRow,
    extend_profile_section,
    register_profile_section,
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


PASSWORD_INFO = gettext_lazy("Changing it signs you out everywhere else.")
SOCIAL_KEY = "connected-accounts"  # the first account's section; the next ones "-2", "-3"...


def user_rows(request):
    """This app's rows of the portal's User section, in the places of its read-only "password" and "email"."""
    user = request.user
    if user.is_directory_account:
        return [
            ProfileRow(_("Password"), _("Your directory's password"), muted=True, key="password",
                       info=_("Change it where your organisation manages its accounts.")),
            ProfileRow(_("Email"), user.email or "-", hint=_("Your directory's address."), key="email"),
        ]  # fmt: skip
    return [password_row(user), email_row(user)]


def password_row(user):
    if user.has_usable_password():
        change = Action(_("Change password"), href=reverse("account_change_password"), icon="lock")
        return ProfileRow(_("Password"), DOTS, info=PASSWORD_INFO, key="password", action=change)
    set_one = Action(_("Set password"), href=reverse("account_set_password"), icon="lock")
    return ProfileRow(_("Password"), _("Not set"), muted=True, key="password", action=set_one)


def email_row(user):
    from allauth.account.models import EmailAddress

    address = EmailAddress.objects.filter(user_id=user.pk, primary=True).first()
    email = address.email if address else user.email
    badge = ("warn", _("Unverified")) if address is not None and not address.verified else None
    change = Action(_("Change email"), href=reverse("account_email"), icon="mail")
    return ProfileRow(_("Email"), email or _("Not set"), muted=not email, badge=badge, key="email", action=change)


def initials(name):
    letters = [part[0] for part in str(name).replace("@", " ").replace(".", " ").split() if part]
    return "".join(letters[:2]).upper() or "?"


class SocialAccountSection(ProfileSection):
    """One connected account ("Google account"), or one provider not connected yet; made per request by
    ConnectedAccountsSection.expand."""

    order = ORDER["sign-in"]
    template_name = "authentication/profile/_social_account.html"

    def __init__(self, key, provider, account=None):
        self.key = key
        self.provider = provider
        self.account = account
        self.title = _("%(provider)s account") % {"provider": provider.name}
        self.description = _("Sign in to %(project)s using your %(provider)s account.") % {
            "project": project_name(), "provider": provider.name
        }

    def actions(self, request):
        name = self.provider.name
        if self.account is None:
            url = self.provider.get_login_url(request, process="connect")
            return [Action(_("Connect %(provider)s account") % {"provider": name}, href=url)]
        url = reverse("admin:authentication_profile_disconnect", args=[self.account.pk])
        label = _("Disconnect %(provider)s account") % {"provider": name}
        return [Action(label, href=url, variant="danger", attrs=opens("dialog", "sm"))]

    def picture(self):
        try:
            url = self.account.get_avatar_url() or ""
        except Exception:  # noqa: BLE001 - a provider's account data we can't read: initials instead
            url = ""
        return url if url.startswith("https://") else ""

    def image_sources(self, request):
        return [self.picture()] if self.account is not None and self.picture() else []

    def context(self, request):
        if self.account is None:
            return {}
        data = self.account.extra_data or {}
        email = data.get("email") or ""
        name = data.get("name") or self.account.get_provider_account().to_str()
        return {"social": {"name": name, "email": email if email != name else "", "picture": self.picture(),
                           "initials": initials(name or email)}}  # fmt: skip


def project_name():
    from superapp.apps.admin_portal.ui import project

    return project.name()


class ConnectedAccountsSection(ProfileSection):
    """Stands for a section per connected account and per configured provider not connected yet (expand)."""

    key = SOCIAL_KEY
    title = gettext_lazy("Connected accounts")
    order = ORDER["sign-in"]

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

    def expand(self, request):
        found = []
        connected = set()
        for account in self.accounts(request):
            connected.add(account.provider)
            found.append((account.get_provider(), account))
        for provider in self.providers(request):
            if provider.id not in connected:
                found.append((provider, None))
        return [SocialAccountSection(social_key(n), provider, account) for n, (provider, account) in enumerate(found)]


def social_key(n):
    return SOCIAL_KEY if n == 0 else f"{SOCIAL_KEY}-{n + 1}"


def social_section_of(request, account):
    """The key of the section that shows ``account``, for a confirmation's Cancel."""
    for section in ConnectedAccountsSection().expand(request):
        if section.account is not None and section.account.pk == account.pk:
            return section.key
    return SOCIAL_KEY


class PasskeysSection(ProfileSection):
    key = "passkeys"
    title = gettext_lazy("Passkeys")
    description = gettext_lazy("Sign in securely with your fingerprint, face, screen lock or a security key.")
    order = ORDER["passkeys"]

    def is_visible(self, request):
        return supported("webauthn")

    def actions(self, request):
        return [Action(_("Add passkey"), href=reverse("mfa_add_webauthn"), icon="plus")]

    def note(self, request):
        return ProfileNote(
            _(
                "Passkeys are easy to set up and can also be used for two-step authentication. A passkey stays on "
                "your device or security key; this site never sees your fingerprint or face."
            )
        )


class TwoStepSection(ProfileSection):
    key = "two-step"
    title = gettext_lazy("Two-step authentication")
    description = gettext_lazy("Increase your account's security by using more than one way to confirm it's you.")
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
        others = second_factor.kinds_of(user)
        token = get_token(request)
        rows = []
        for app in authenticators(user, "totp")[:1]:
            rows.append(self.app_row(app, default, others, token))
        for passkey in authenticators(user, "webauthn"):
            rows.append(self.passkey_row(passkey, default, others, token))
        columns = [_("Method"), _("Device"), ProfileColumn(_("Date added"), sort="added")]
        return ProfileTable(columns, rows, empty=_("No two-step methods yet."), sorted_by="added")

    @staticmethod
    def make_default(kind, default, others, token):
        if kind == default or not others - {kind}:
            return []
        url = reverse("admin:authentication_profile_default_method", args=[kind])
        return [MenuItem(_("Make default"), href=url, icon="check", post=True, token=token)]

    def app_row(self, app, default, others, token):
        menu = self.make_default("totp", default, others, token)
        if may_remove(app):
            menu.append(dialog(_("Remove"), reverse("admin:authentication_profile_remove_app"), icon="trash",
                               danger=True))  # fmt: skip
        return self.row(_("Authenticator app"), "", app, "totp", default, menu)

    def passkey_row(self, passkey, default, others, token):
        wrapped = passkey.wrap()
        menu = [MenuItem(_("Rename"), href=reverse("mfa_edit_webauthn", args=[passkey.pk]), icon="edit")]
        menu += self.make_default("webauthn", default, others, token)
        if may_remove(passkey):
            remove = reverse("admin:authentication_profile_remove_passkey", args=[passkey.pk])
            menu.append(dialog(_("Remove"), remove, icon="trash", danger=True))
        method = _("Passkey") if wrapped.is_passwordless else _("Security key")
        return self.row(method, wrapped.name, passkey, "webauthn", default, menu)

    @staticmethod
    def row(method, device, authenticator, kind, default, menu):
        from django.utils import formats, timezone

        added = timezone.localtime(authenticator.created_at)
        badges = [("neutral", _("Default"))] if kind == default else []
        return ProfileTableRow([method, device, formats.date_format(added, "DATE_FORMAT")], label=device or method,
                               badges=badges, menu=menu, sort_values={"added": added})  # fmt: skip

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


SECTIONS = (ConnectedAccountsSection(), PasskeysSection(), TwoStepSection(), SessionsSection())


def register() -> None:
    for section in SECTIONS:
        register_profile_section(section)
    extend_profile_section("user", rows=user_rows)
