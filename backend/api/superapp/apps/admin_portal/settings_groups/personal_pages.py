"""The personal settings, a page each (DESIGN_SYSTEM.md §15): open to everyone the admin lets in, under the
breadcrumb "Settings". Their forms are in personal.py.

    settings/personal/                      admin:settings_personal: goes to Profile (the older one-page address)
    settings/personal/profile/              ProfileSettingsPage (admin:settings_profile): the name, saved with its
                                            section's Save; the sign-in name and the email address only shown
    settings/personal/appearance/           AppearanceSettingsPage (admin:settings_appearance)
    settings/personal/notifications/        NotificationsSettingsPage (admin:settings_notifications)
    settings/personal/appearance/apply/     admin:settings_appearance_apply: POST one of theme, density, motion or
                                            language
    settings/personal/notifications/apply/  admin:settings_notifications_apply: POST one box

Appearance and Notifications apply each choice at once: htmx posts the one value to the page's apply URL, whose answer
is the toast ("Saved", or "Couldn't save" with status 400) out of band. Without scripts their page shows a Save that
posts every value to the page itself.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_POST

from ..ui import preferences
from ..ui.pages import Crumb
from ..ui.views import UIPage
from .personal import (
    AppearanceForm,
    NotificationsForm,
    follow_language,
    identity_rows,
    one_field_form,
    profile_form_class,
    record_profile,
)

if TYPE_CHECKING:
    from django import forms


class PersonalPage(UIPage):
    """What the personal pages share: everyone the admin lets in, the breadcrumb "Settings"."""

    permission = None

    def get_breadcrumbs(self) -> list[Crumb]:
        return [Crumb(gettext_lazy("Settings"), reverse("admin:settings"))]


class ProfileSettingsPage(PersonalPage):
    """The person's name (the user model's first and last name, when it has them), and how they sign in, read only."""

    title = gettext_lazy("Profile")
    summary = gettext_lazy("How you appear to the people you work with.")
    template_name = "admin_portal/settings_groups/profile.html"
    # The name section alone: the answer to an htmx request whose target is it (its Save swaps only it).
    section_id = "section-name"
    section_template = "admin_portal/settings_groups/_profile_name.html"

    def section_only(self) -> bool:
        htmx = self.request.htmx
        return htmx.partial and htmx.target == self.section_id

    def get_template_names(self) -> list[str]:
        return [self.section_template if self.section_only() else self.template_name]

    def get_form(self, data: Any = None) -> forms.ModelForm | None:
        form_class = profile_form_class(self.request)
        return form_class(data, instance=self.request.user) if form_class else None

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.setdefault("form", self.get_form())
        context["identity"] = identity_rows(self.request.user, context.get("account_links") or [])
        context["section_only"] = self.section_only()
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        form = self.get_form(request.POST)
        if form is None:  # the user model has no name to change here
            raise Http404
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form), status=400)
        if form.has_changed():
            with transaction.atomic():
                form.save()
                record_profile(request, form)
        messages.success(request, _("Profile saved"))
        return HttpResponseRedirect(reverse("admin:settings_profile"))


class AppearanceSettingsPage(PersonalPage):
    """Mode, density and motion as tiles and the language, each applied at once; the project's theme only shown."""

    title = gettext_lazy("Appearance")
    summary = gettext_lazy("How the admin looks for you, in every browser you sign in from.")
    template_name = "admin_portal/settings_groups/appearance.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        from .. import themes  # noqa: PLC0415

        context = super().get_context_data(**kwargs)
        context.setdefault("form", AppearanceForm(initial=AppearanceForm.initial_for(self.request.user)))
        context["project_theme"] = themes.active()
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """Without scripts: every value at once, with the page's Save."""
        form = AppearanceForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form), status=400)
        language_before = preferences.stored(request.user)["language"]
        preferences.save(request.user, request=request, **form.cleaned_data)
        messages.success(request, _("Settings saved"))
        response = HttpResponseRedirect(reverse("admin:settings_appearance"))
        follow_language(response, request, language_before, form.cleaned_data["language"])
        return response


class NotificationsSettingsPage(PersonalPage):
    """Per kind of notification, in the app and by email: a box each, applied at once."""

    title = gettext_lazy("Notifications")
    summary = gettext_lazy("What you hear about. Action required stays on top of the bell's list.")
    template_name = "admin_portal/settings_groups/notifications.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.setdefault("form", NotificationsForm(initial=NotificationsForm.initial_for(self.request.user)))
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """Without scripts: every box at once, with the page's Save."""
        form = NotificationsForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form), status=400)
        form.save(request.user)
        messages.success(request, _("Settings saved"))
        return HttpResponseRedirect(reverse("admin:settings_notifications"))


def _applied(request: HttpRequest, *, saved: bool) -> TemplateResponse:
    """The answer to a choice applied at once: its toast, out of band ("Couldn't save" with status 400)."""
    if saved:
        messages.success(request, _("Saved"))
    else:
        messages.error(request, _("Couldn't save"))
    return TemplateResponse(request, "ui/shell/toasts_oob.html", status=200 if saved else 400)


@require_POST
def apply_appearance(request: HttpRequest) -> HttpResponse:
    """One of mode, density, motion or language, saved at once. A new language loads the page again (HX-Refresh),
    which shows the toast in that language."""
    form = one_field_form(AppearanceForm(request.POST))
    if form is None or not form.is_valid():
        return _applied(request, saved=False)
    ((name, value),) = form.cleaned_data.items()
    language_before = preferences.stored(request.user)["language"]
    preferences.save(request.user, request=request, **{name: value})
    if name != "language":
        return _applied(request, saved=True)
    messages.success(request, _("Saved"))
    response = HttpResponse(headers={"HX-Refresh": "true"})
    follow_language(response, request, language_before, value)
    return response


@require_POST
def apply_notification(request: HttpRequest) -> HttpResponse:
    """One box of the notification preferences (a kind, in the app or by email), saved at once."""
    form = one_field_form(NotificationsForm(request.POST))
    if form is None or not form.is_valid():
        return _applied(request, saved=False)
    form.save(request.user)
    return _applied(request, saved=True)
