"""The portal's own sections of Personal details (profile.py): User, Sign-in and Language.

    User      the name (the user model's first and last name, when it has them), edited in the dialog; a change is
              recorded in the audit trail (field names only, personal.py record_profile)
    Sign-in   the sign-in name and the email address, read only: either is how people sign in (or reset their
              password), so a stolen session must not change it here. "Change in account settings" leads to the
              first UNFOLD["ACCOUNT"]["navigation"] page. An app that owns sign-in (the authentication component)
              registers "sign-in" and replaces this section.
    Language  the admin's language (admin_portal.UserPreference, ui/preferences.py): "Auto-detect" follows the
              browser, and the hint names the language it found; saved with the Save on the title's row
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.db import transaction
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from ..ui import preferences
from ..ui.pages import Action
from .personal import LanguageForm, browser_language, follow_language, identity_rows, profile_form_class, record_profile
from .profile import ACCOUNT_ID, ORDER, ProfileRow, ProfileSection

if TYPE_CHECKING:
    from django import forms
    from django.http import HttpRequest, HttpResponse


def account_links(request: HttpRequest) -> list[dict[str, Any]]:
    """The project's account pages (UNFOLD["ACCOUNT"]["navigation"]), as the account menu lists them."""
    from ..sites import superapp_admin_site  # noqa: PLC0415

    return superapp_admin_site._get_account_links(request)  # noqa: SLF001 - unfold's own reading of the setting


class UserSection(ProfileSection):
    key = "user"
    title = gettext_lazy("User")
    description = gettext_lazy("How you appear to the people you work with.")
    order = ORDER["user"]
    edit_title = gettext_lazy("Edit name")
    saved_message = gettext_lazy("Profile saved")
    also_refresh = (ACCOUNT_ID,)  # the sidebar's account shows the name

    def is_visible(self, request: HttpRequest) -> bool:
        return profile_form_class(request) is not None

    def rows(self, request: HttpRequest) -> list[ProfileRow]:
        name = request.user.get_full_name()
        return [ProfileRow(_("Name"), name or _("Not set"), muted=not name)]

    def get_form(self, request: HttpRequest, data: Any = None) -> forms.ModelForm | None:
        form_class = profile_form_class(request)
        return form_class(data, instance=request.user) if form_class else None

    def save(self, request: HttpRequest, form: forms.ModelForm) -> None:
        if not form.has_changed():
            return
        with transaction.atomic():
            form.save()
            record_profile(request, form)


class SignInSection(ProfileSection):
    key = "sign-in"
    title = gettext_lazy("Sign-in")
    description = gettext_lazy("What you sign in with. It is never changed here.")
    order = ORDER["sign-in"]

    def rows(self, request: HttpRequest) -> list[ProfileRow]:
        found = []
        for row in identity_rows(request.user, account_links(request)):
            change = Action(_("Change in account settings"), href=row["change"]) if row["change"] else None
            found.append(ProfileRow(row["label"], row["value"] or "-", hint=row["hint"], action=change))
        return found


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


BUILT_IN: tuple[ProfileSection, ...] = (UserSection(), SignInSection(), LanguageSection())
