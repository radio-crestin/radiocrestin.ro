"""The forms of the personal settings: what everyone signed in chooses for themselves (the pages: personal_pages.py;
the sections of Personal details: profile_sections.py).

    Personal details  ProfileForm: a ModelForm of the user model's first and last name, when it has them; a change is
                      recorded in the audit trail (field names only). The sign-in name and the email address are only
                      shown (identity_rows): either is how people sign in (or reset their password), so a stolen
                      session must not change it here. "Change in account settings" leads to the first
                      UNFOLD["ACCOUNT"]["navigation"] page (the authentication component's), which confirms who is
                      asking. LanguageForm: the admin's language, "Auto-detect" naming what the browser asks for.
    Appearance        AppearanceForm: mode, density, motion and page width (admin_portal.UserPreference,
                      ui/preferences.py); the theme is the project's (SUPERAPP_THEME) and only shown
    Notifications     NotificationsForm: per kind, in the app and by email (admin_portal.NotificationPreference);
                      notify() skips who turned a kind off in the app; email is recorded for a mailer of the project's
                      own

Appearance and Notifications apply each choice at once: ``one_field_form`` binds their form to the one value a
request sends.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.forms.models import modelform_factory
from django.utils.translation import get_language_info, get_supported_language_variant, gettext_lazy
from django.utils.translation import gettext as _
from unfold.admin import ModelAdmin
from unfold.widgets import UnfoldAdminSelectWidget, UnfoldBooleanWidget

from ..notifications.models import Kind
from ..notifications.services import preferences_of, save_preferences
from ..ui import preferences
from ..ui.models import Density, Motion, PageWidth, Theme

if TYPE_CHECKING:
    from django.db.models import Model
    from django.http import HttpRequest, HttpResponse

PROFILE_FIELDS = ("first_name", "last_name")
PROFILE_AUDIT_ACTION = "account.profile_changed"
# Each kind's row in Notifications: its name there and what it is.
KINDS = {
    Kind.ACTION_REQUIRED: (
        gettext_lazy("Action required"),
        gettext_lazy("Something you must do, like a failed payout or a verification."),
    ),
    Kind.UPDATE: (gettext_lazy("Updates"), gettext_lazy("News and finished jobs, like an export that is ready.")),
}


class ProfileForm(forms.ModelForm):
    """The person's own name and email address, as the user model checks them."""


def profile_fields(user_model: type[Model]) -> list[str]:
    """The name fields the user model has and lets people edit; never its sign-in name (``USERNAME_FIELD``, whatever
    it is) nor its email address."""
    editable = {field.name for field in user_model._meta.get_fields() if getattr(field, "editable", False)}
    never = {getattr(user_model, "USERNAME_FIELD", "username"), user_model.get_email_field_name()}
    return [name for name in PROFILE_FIELDS if name in editable and name not in never]


def identity_rows(user: Any, account_links: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The sign-in name and the email address, shown read only; the email (or a sign-in name that is the email) with
    "Change in account settings" when the project has account pages."""
    user_model = get_user_model()
    sign_in, email = user_model.USERNAME_FIELD, user_model.get_email_field_name()
    # The first account page that isn't a dialog (a dialog link, such as the password change, is not where the email
    # changes).
    change = next((link["link"] for link in account_links if not link.get("dialog")), "")
    rows = [
        {
            "label": user_model._meta.get_field(sign_in).verbose_name,
            "value": user.get_username(),
            "hint": _("What you sign in with."),
            "change": change if sign_in == email else "",
        }
    ]
    has_email = any(field.name == email for field in user_model._meta.get_fields())
    if has_email and email != sign_in:
        rows.append(
            {"label": user_model._meta.get_field(email).verbose_name, "value": getattr(user, email, ""), "hint": "",
             "change": change}
        )  # fmt: skip
    return rows


def profile_form_class(request: HttpRequest) -> type[forms.ModelForm] | None:
    """The profile's ModelForm with the admin's widgets, or None when the user model has none of those fields."""
    from ..sites import superapp_admin_site  # noqa: PLC0415

    user_model = get_user_model()
    fields = profile_fields(user_model)
    if not fields:
        return None
    admin = ModelAdmin(user_model, superapp_admin_site)

    def formfield(db_field: Any, **kwargs: Any) -> Any:
        return admin.formfield_for_dbfield(db_field, request, **kwargs)

    return modelform_factory(user_model, form=ProfileForm, fields=fields, formfield_callback=formfield)


def language_name(code: str) -> str:
    """The language's own name for itself ("Deutsch"), else the project's name for it."""
    try:
        return get_language_info(code)["name_local"].capitalize()
    except KeyError:
        return str(dict(settings.LANGUAGES).get(code, code))


def language_choices(blank: Any = None) -> list[tuple[str, str]]:
    found = [("", blank or gettext_lazy("The browser's language"))]
    found += [(code, language_name(code)) for code, _name in settings.LANGUAGES]
    return found


def browser_language(request: HttpRequest) -> str:
    """The project's language the browser asks for first (Accept-Language), else the project's own (LANGUAGE_CODE):
    what "Auto-detect" chooses."""
    for part in request.headers.get("Accept-Language", "").split(","):
        tag = part.split(";")[0].strip()
        if not tag or tag == "*":
            continue
        try:
            return get_supported_language_variant(tag)
        except LookupError:
            continue
    return get_supported_language_variant(settings.LANGUAGE_CODE)


class LanguageForm(forms.Form):
    """The admin's language: one of the project's (settings.LANGUAGES), or "Auto-detect" (blank) for the browser's.
    With one language there is nothing to choose: the field is left out, so a post can't set one."""

    language = forms.ChoiceField(
        label=gettext_lazy("Language"), choices=(), required=False, widget=UnfoldAdminSelectWidget
    )

    def __init__(self, *args: Any, detected: str = "", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if not preferences.languages_to_choose():
            del self.fields["language"]
            return
        field = self.fields["language"]
        field.choices = language_choices(blank=_("Auto-detect"))
        if detected:
            field.help_text = _("Auto-detect chooses %(language)s, the language your browser asks for.") % {
                "language": language_name(detected)
            }


# The radio buttons of the mode cards and the segmented controls: the label is what people see and click.
HIDDEN_RADIO = forms.RadioSelect(attrs={"class": "el-sr"})


class AppearanceForm(forms.Form):
    """Mode, density, motion and page width: the person's preferences (saved by ui/preferences.save). The language is
    on Personal details (LanguageForm)."""

    theme = forms.ChoiceField(label=gettext_lazy("Mode"), choices=Theme.choices, widget=HIDDEN_RADIO)
    density = forms.ChoiceField(label=gettext_lazy("Density"), choices=Density.choices, widget=HIDDEN_RADIO)
    motion = forms.ChoiceField(
        label=gettext_lazy("Motion"),
        choices=Motion.choices,
        widget=HIDDEN_RADIO,
        help_text=gettext_lazy("Reduced: no movement that isn't needed, whatever the system says."),
    )
    page_width = forms.ChoiceField(
        label=gettext_lazy("Page width"),
        choices=PageWidth.choices,
        widget=HIDDEN_RADIO,
        help_text=gettext_lazy("For records, the overview and settings. Lists always use the whole width."),
    )

    @staticmethod
    def initial_for(user: Any) -> dict[str, str]:
        """The stored preferences, a blank one shown as what applies (System, Comfortable, Centred)."""
        stored = preferences.stored(user)
        return {
            "theme": stored.get("theme") or Theme.SYSTEM,
            "density": stored.get("density") or Density.COMFORTABLE,
            "motion": stored.get("motion") or Motion.SYSTEM,
            "page_width": stored.get("page_width") or PageWidth.CENTRED,
        }


class InstantChoiceForm(AppearanceForm, LanguageForm):
    """What the apply URL takes, one at a time: Appearance's choices and the language (account menus of projects)."""


class NotificationsForm(forms.Form):
    """Per kind of notification: in the app and by email (two boxes each)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for kind in Kind:
            for channel, label in (("in_app", _("In the app")), ("email", _("By email"))):
                self.fields[f"{kind.value}_{channel}"] = forms.BooleanField(
                    label=label, required=False, widget=UnfoldBooleanWidget
                )

    @staticmethod
    def initial_for(user: Any) -> dict[str, bool]:
        return {
            f"{kind}_{channel}": value
            for kind, channels in preferences_of(user).items()
            for channel, value in channels.items()
        }

    def kinds(self) -> list[dict[str, Any]]:
        """One row per kind: its name, what it is, its two boxes (in the app, by email)."""
        return [
            {"label": KINDS[kind][0], "hint": KINDS[kind][1],
             "boxes": [self[f"{kind.value}_in_app"], self[f"{kind.value}_email"]]}
            for kind in Kind
        ]  # fmt: skip

    def save(self, user: Any) -> None:
        """Store the boxes this form has (every one, or the one ``one_field_form`` left), the others as they are."""
        choices = preferences_of(user)
        for name, value in self.cleaned_data.items():
            kind, channel = _kind_and_channel(name)
            choices[kind][channel] = value
        save_preferences(user, choices)


def _kind_and_channel(name: str) -> tuple[str, str]:
    """A box's kind and channel: "action_required_in_app" is ("action_required", "in_app")."""
    for channel in ("in_app", "email"):
        if name.endswith(f"_{channel}"):
            return name.removesuffix(f"_{channel}"), channel
    msg = f"No notification box called {name!r}."
    raise ValueError(msg)


def one_field_form(form: forms.Form) -> forms.Form | None:
    """``form`` (bound) left with the one field its data sends, for a choice applied at once; None when the data sends
    none of its fields or several."""
    sent = [name for name in form.fields if form.add_prefix(name) in form.data]
    if len(sent) != 1:
        return None
    form.fields = {sent[0]: form.fields[sent[0]]}
    return form


def follow_language(response: HttpResponse, request: HttpRequest, before: str, after: str) -> None:
    """The browser's language cookie follows a changed language (LocaleMiddleware reads it before sign-in)."""
    if after == before:
        return
    if after:
        response.set_cookie(
            settings.LANGUAGE_COOKIE_NAME, after, secure=request.is_secure(), httponly=True, samesite="Lax"
        )
    else:
        response.delete_cookie(settings.LANGUAGE_COOKIE_NAME, samesite="Lax")


def record_profile(request: HttpRequest, form: forms.ModelForm) -> None:
    """The audit entry of a changed profile: the changed fields' labels, never their values."""
    from ..audit import record  # noqa: PLC0415

    labels = [str(form.fields[name].label) for name in form.changed_data]
    record(PROFILE_AUDIT_ACTION, request=request, obj=request.user, details={"fields": labels})
