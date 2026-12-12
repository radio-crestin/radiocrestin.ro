"""The personal settings, a page each (DESIGN_SYSTEM.md §15): open to everyone the admin lets in, under the
breadcrumb "Settings". Their forms are in personal.py.

    settings/personal/                      admin:settings_personal: goes to Personal details (the older one-page
                                            address)
    settings/personal/profile/              ProfileSettingsPage (admin:settings_profile): Personal details, the
                                            sections of profile.py (the portal's and other apps'); a POST of first
                                            and last name saves the name (the older form)
    settings/personal/profile/<key>/edit/   ProfileSectionEditView (admin:settings_profile_edit): a section's form, in
                                            the dialog or as a page, or the Save of an inline section
    settings/personal/appearance/           AppearanceSettingsPage (admin:settings_appearance)
    settings/personal/notifications/        NotificationsSettingsPage (admin:settings_notifications)
    settings/personal/appearance/apply/     admin:settings_appearance_apply: POST one of theme, density, motion, page
                                            width or language
    settings/personal/notifications/apply/  admin:settings_notifications_apply: POST one box

Appearance and Notifications apply each choice at once: htmx posts the one value to the page's apply URL, whose answer
is the toast ("Saved", or "Couldn't save" with status 400) out of band. Without scripts their page shows a Save that
posts every value to the page itself.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views import View
from django.views.decorators.http import require_POST

from ..ui import containers, preferences
from ..ui.htmx import is_htmx
from ..ui.pages import Crumb
from ..ui.record_views import dialog_response
from ..ui.views import UIPage
from .personal import (
    AppearanceForm,
    InstantChoiceForm,
    NotificationsForm,
    follow_language,
    one_field_form,
)
from .profile import (
    ACCOUNT_ID,
    ACCOUNT_TEMPLATE,
    ShownSection,
    dialog_actions,
    image_sources,
    section_for,
    section_url,
    visible_sections,
)

if TYPE_CHECKING:
    from django import forms

    from .profile import ProfileSection


class PersonalPage(UIPage):
    """What the personal pages share: everyone the admin lets in, the breadcrumb "Settings"."""

    permission = None

    def get_breadcrumbs(self) -> list[Crumb]:
        return [Crumb(gettext_lazy("Settings"), reverse("admin:settings"))]


class ProfileSettingsPage(PersonalPage):
    """Personal details: the sections of profile.py, in their order, each the person may see. An htmx request whose
    target is a section's id (``section-<key>``, after its dialog saved) gets that section alone, with the toasts out
    of band; one whose target is the sidebar's account (``ACCOUNT_ID``, after the name changed) gets the account."""

    title = gettext_lazy("Personal details")
    summary = gettext_lazy("Your name, your language and how you sign in.")
    template_name = "admin_portal/settings_groups/profile.html"
    section_template = "admin_portal/settings_groups/_profile_section.html"

    def asked_section(self, sections: list[ShownSection]) -> ShownSection | None:
        htmx = self.request.htmx
        if not (htmx.partial and htmx.target):
            return None
        return next((section for section in sections if section.id == htmx.target), None)

    asked: ShownSection | None = None

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        bound = kwargs.pop("bound", {})
        context = super().get_context_data(**kwargs)
        sections = visible_sections(self.request)
        self.image_sources = tuple(image_sources(sections, self.request))
        shown = [ShownSection.of(found, self.request, bound.get(found.key)) for found in sections]
        self.asked = self.asked_section(shown)
        context.update(
            sections=shown,
            section=self.asked,
            section_only=self.asked is not None,
            guarded=any(section.inline for section in shown),
        )
        return context

    image_sources: tuple[str, ...] = ()

    def render_to_response(self, context: dict[str, Any], **kwargs: Any) -> HttpResponse:
        return allow_images(super().render_to_response(context, **kwargs), self.image_sources)

    def get_template_names(self) -> list[str]:
        if self.asked is not None:
            return [self.section_template]
        htmx = self.request.htmx
        return [ACCOUNT_TEMPLATE if htmx.partial and htmx.target == ACCOUNT_ID else self.template_name]

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """The older form of the page: first and last name, saved as the User section saves them."""
        section = section_for(request, "user")
        if section is None:  # the user model has no name to change here
            raise Http404
        return save_section(request, section)


def allow_images(response: HttpResponse, origins: tuple[str, ...]) -> HttpResponse:
    """The project's Content Security Policy (and its report-only one) with ``origins`` added to img-src, on this
    answer only: the sections' pictures (profile.py image_sources), never a script or a style."""
    if not origins:
        return response
    for setting, attribute in (("SECURE_CSP", "_csp_config"), ("SECURE_CSP_REPORT_ONLY", "_csp_ro_config")):
        policy = getattr(response, attribute, None) or getattr(settings, setting, None) or {}
        if policy:
            images = list(policy.get("img-src", policy.get("default-src", [])))
            setattr(response, attribute, {**policy, "img-src": [*images, *(o for o in origins if o not in images)]})
    return response


def render_profile(request: HttpRequest, bound: dict[str, forms.Form], status: int) -> HttpResponse:
    """Personal details with a section's form as it came back (its errors)."""
    page = ProfileSettingsPage()
    page.setup(request)
    response = page.render_to_response(page.get_context_data(bound=bound), status=status)
    return response.render()


def save_section(request: HttpRequest, section: ProfileSection) -> HttpResponse:
    """Validate and save a section's posted form: the section again after it (the dialog closes and the section
    re-renders; a page goes back to the section), the form with its errors otherwise."""
    in_container = bool(containers.container_of(request)) or is_htmx(request)
    form = section.get_form(request, request.POST)
    if form is None:
        raise Http404
    if not form.is_valid():
        if section.edit == "inline" and not in_container:
            return render_profile(request, {section.key: form}, status=400)
        return dialog_response(request, edit_context(request, section, form))
    with transaction.atomic():
        section.save(request, form)
    messages.success(request, str(section.saved_message))
    if in_container:
        response: HttpResponse = containers.saved(f"section-{section.key}", *section.also_refresh)
    else:
        response = HttpResponseRedirect(section_url(section.key))
    section.finish(request, form, response)
    return response


def edit_context(request: HttpRequest, section: ProfileSection, form: forms.Form) -> dict[str, Any]:
    """The section's form for dialog_response: in the dialog, or as a page of the admin (its shell's context)."""
    from ..sites import superapp_admin_site  # noqa: PLC0415

    in_container = bool(containers.container_of(request)) or is_htmx(request)
    return {
        **({} if in_container else superapp_admin_site.each_context(request)),
        "title": section.get_edit_title(),
        "form": form,
        "url": section.edit_url(),
        "submit": _("Save"),
        "cancel": section_url(section.key),
        "size": "",
        # The fields, then the section's other changes, each its own flow ("Change password"): profile.py
        # dialog_actions.
        "template": "admin_portal/settings_groups/_profile_edit.html",
        "actions": dialog_actions(section, request),
    }


class ProfileSectionEditView(View):
    """A section's form (profile.py): GET, the dialog's content (a page of the admin without scripts); POST, the save
    (save_section). A section the person may not see, or one without a form, is not found; an inline section's form is
    on Personal details itself."""

    http_method_names = ["get", "post"]

    def dispatch(self, request: HttpRequest, *args: Any, key: str = "", **kwargs: Any) -> HttpResponse:
        section = section_for(request, key)
        if section is None or section.get_form(request) is None:
            raise Http404
        self.section = section
        return super().dispatch(request, *args, **kwargs)

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if self.section.edit == "inline":
            return HttpResponseRedirect(section_url(self.section.key))
        return dialog_response(request, edit_context(request, self.section, self.section.get_form(request)))

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        return save_section(request, self.section)


class AppearanceSettingsPage(PersonalPage):
    """Mode, density, motion and page width as tiles, each applied at once; the project's theme only shown."""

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
        preferences.save(request.user, request=request, **form.cleaned_data)
        messages.success(request, _("Settings saved"))
        return HttpResponseRedirect(reverse("admin:settings_appearance"))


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
    """One of mode, density, motion, page width or language, saved at once. A new language loads the page again
    (HX-Refresh), which shows the toast in that language."""
    form = one_field_form(InstantChoiceForm(request.POST))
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
