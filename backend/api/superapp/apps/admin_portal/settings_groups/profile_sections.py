"""The portal's own sections of Personal details (profile.py): User and Language.

    User      Stripe's User section: the name (the user model's first and last name, when it has them), edited in the
              dialog, a change recorded in the audit trail (field names only, personal.py record_profile); then how
              the person signs in, read only: the sign-in name when it isn't the email address, the password (dots,
              or "Not set") and the email address. Either is how people sign in (or reset their password), so a stolen
              session must not change it here. With account pages (UNFOLD["ACCOUNT"]["navigation"]) the dialog
              offers "Change in account settings". An app that owns sign-in (the authentication component) puts its
              own "password" and "email" rows in their place (profile.py extend_profile_section), with the ways to
              change them its flows guard.
    Language  the admin's language (admin_portal.UserPreference, ui/preferences.py): "Auto-detect" follows the
              browser, and the hint names the language it found; saved with the Save on the title's row
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from ..ui import preferences
from ..ui.pages import Action
from .personal import LanguageForm, browser_language, follow_language, profile_form_class, record_profile
from .profile import ACCOUNT_ID, ORDER, ProfileRow, ProfileSection

if TYPE_CHECKING:
    from django import forms
    from django.http import HttpRequest, HttpResponse


def account_links(request: HttpRequest) -> list[dict[str, Any]]:
    """The project's account pages (UNFOLD["ACCOUNT"]["navigation"]), as the account menu lists them."""
    from ..sites import superapp_admin_site  # noqa: PLC0415

    return superapp_admin_site._get_account_links(request)  # noqa: SLF001 - unfold's own reading of the setting


DOTS = "••••••••••"


class UserSection(ProfileSection):
    key = "user"
    title = gettext_lazy("User")
    order = ORDER["user"]
    edit_title = gettext_lazy("Edit user")
    saved_message = gettext_lazy("Profile saved")
    also_refresh = (ACCOUNT_ID,)  # the sidebar's account shows the name

    def rows(self, request: HttpRequest) -> list[ProfileRow]:
        user = request.user
        user_model = get_user_model()
        sign_in, email_field = user_model.USERNAME_FIELD, user_model.get_email_field_name()
        has_email = any(field.name == email_field for field in user_model._meta.get_fields())
        change = self.account_settings(request)
        found = []
        if profile_form_class(request) is not None:
            name = user.get_full_name()
            found.append(ProfileRow(_("Name"), name or _("Not set"), muted=not name, key="name"))
        address = getattr(user, email_field, "") if has_email else ""
        if sign_in != email_field and (not has_email or user.get_username() != address):
            label = user_model._meta.get_field(sign_in).verbose_name
            found.append(ProfileRow(label, user.get_username(), key="username",
                                    action=None if has_email else change))  # fmt: skip
        found.append(self.password_row(user))
        if has_email:
            found.append(ProfileRow(_("Email"), address or _("Not set"), muted=not address, key="email", action=change))
        return found

    @staticmethod
    def password_row(user: Any) -> ProfileRow:
        info = _("Kept only as a one-way hash: nobody can read it, not even an administrator.")
        if user.has_usable_password():
            return ProfileRow(_("Password"), DOTS, info=info, key="password")
        return ProfileRow(_("Password"), _("Not set"), muted=True, info=info, key="password")

    @staticmethod
    def account_settings(request: HttpRequest) -> Action | None:
        """The project's first account page, where the email is changed (UNFOLD["ACCOUNT"]["navigation"])."""
        links = account_links(request)
        return Action(_("Change in account settings"), href=links[0]["link"]) if links else None

    def get_form(self, request: HttpRequest, data: Any = None) -> forms.ModelForm | None:
        form_class = profile_form_class(request)
        return form_class(data, instance=request.user) if form_class else None

    def save(self, request: HttpRequest, form: forms.ModelForm) -> None:
        if not form.has_changed():
            return
        with transaction.atomic():
            form.save()
            record_profile(request, form)


class LanguageSection(ProfileSection):
    key = "language"
    title = gettext_lazy("Language")
    description = gettext_lazy("The admin's language, in every browser you sign in from.")
    order = ORDER["language"]
    edit = "inline"
    saved_message = gettext_lazy("Language saved")

    def is_visible(self, request: HttpRequest) -> bool:
        return preferences.languages_to_choose()  # one language: nothing to choose

    def get_form(self, request: HttpRequest, data: Any = None) -> LanguageForm:
        detected = browser_language(request)
        if data is not None:
            return LanguageForm(data, detected=detected)
        return LanguageForm(initial={"language": preferences.stored(request.user)["language"]}, detected=detected)

    def save(self, request: HttpRequest, form: LanguageForm) -> None:
        form.before = preferences.stored(request.user)["language"]
        preferences.save(request.user, request=request, language=form.cleaned_data["language"])

    def finish(self, request: HttpRequest, form: LanguageForm, response: HttpResponse) -> None:
        follow_language(response, request, form.before, form.cleaned_data["language"])


BUILT_IN: tuple[ProfileSection, ...] = (UserSection(), LanguageSection())
