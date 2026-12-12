"""The dialogs of this app's sections of Personal details (profile_sections.py), pages of the admin (urls.py; the
admin's sign-in and staff check first).

Each confirmation is a GET: the portal's small dialog when the page asks for one (``X-UI-Container``), else a page of
the admin. Its form posts as a page (not by htmx) to the view that already does the change, with a reauthentication
on the way where that view asks for one, which then finishes the action:

    settings/personal/passkeys/<pk>/remove/      admin:authentication_profile_remove_passkey
                                                 to allauth's mfa_remove_webauthn (this app's RemovePasskeyView)
    settings/personal/two-step/app/remove/       admin:authentication_profile_remove_app
                                                 to allauth's mfa_deactivate_totp
    settings/personal/two-step/add/              admin:authentication_profile_add_method
                                                 the methods to add, each a link to allauth's page for it
    settings/personal/accounts/<pk>/disconnect/  admin:authentication_profile_disconnect
                                                 to allauth's socialaccount_connections
    settings/personal/sessions/sign-out-others/  admin:authentication_profile_sign_out_others
                                                 to allauth's usersessions_list

Two are this app's own POSTs:

    settings/personal/sessions/<pk>/sign-out/    admin:authentication_profile_sign_out_session
                                                 ends one other session (allauth's end_sessions)
    settings/personal/two-step/default/<kind>/   admin:authentication_profile_default_method
                                                 the default method (second_factor.make_default)

Only the person's own authenticators, accounts and sessions are found; anything else is a 404.
"""

from __future__ import annotations

from django.apps import apps
from django.contrib import messages
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from superapp.apps.admin_portal.settings_groups.profile import section_url
from superapp.apps.admin_portal.ui.containers import container_of
from superapp.apps.admin_portal.ui.htmx import is_htmx

from . import second_factor
from .profile_sections import TwoStepSection, authenticators, may_remove, social_section_of, supported

CONFIRM = "authentication/profile/confirm.html"
HIDDEN = "authentication/profile/_hidden.html"
ADD_METHOD = "authentication/profile/add_method.html"


def in_dialog(request) -> bool:
    return bool(container_of(request)) or is_htmx(request)


def admin_page(request, template, context):
    from superapp.apps.admin_portal.sites import superapp_admin_site

    return TemplateResponse(request, template, {**superapp_admin_site.each_context(request), **context})


def confirm(request, *, title, notice, url, submit, section, hidden=()):
    """A confirmation whose form posts ``hidden`` to ``url`` as a page; Cancel goes back to the ``section``."""
    context = {"title": title, "notice": notice, "url": url, "submit": submit, "danger": True, "hidden": list(hidden),
               "cancel": section_url(section), "size": "sm", "template": HIDDEN}  # fmt: skip
    if in_dialog(request):
        return TemplateResponse(request, CONFIRM, context)
    return admin_page(request, "ui/record/dialog_page.html", context)


def own_authenticator(request, kind, pk=None):
    from allauth.mfa.models import Authenticator

    if not supported(kind):
        raise Http404
    found = Authenticator.objects.filter(user_id=request.user.pk, type=kind)
    return get_object_or_404(found, pk=pk) if pk is not None else get_object_or_404(found.order_by("pk")[:1])


@require_GET
def remove_passkey(request, pk):
    passkey = own_authenticator(request, "webauthn", pk)
    if not may_remove(passkey):
        raise Http404
    name = passkey.wrap().name
    return confirm(
        request,
        title=_("Remove passkey"),
        notice=_("“%(name)s” no longer confirms it's you. You may be asked to confirm it's you first.")
        % {"name": name},
        url=reverse("mfa_remove_webauthn", args=[passkey.pk]),
        submit=_("Remove passkey"),
        section="two-step",
        # In the form, not the address: allauth finishes a POST held for a reauthentication only at its own path.
        hidden=[("next", section_url("two-step"))],
    )


@require_GET
def remove_app(request):
    app = own_authenticator(request, "totp")
    if not may_remove(app):
        raise Http404
    return confirm(
        request,
        title=_("Remove authenticator app"),
        notice=_(
            "Codes from your authenticator app no longer sign you in. You may be asked to confirm it's you first."
        ),
        url=reverse("mfa_deactivate_totp"),
        submit=_("Remove app"),
        section="two-step",
    )


@require_GET
def add_method(request):
    user = request.user
    choices = []
    if supported("totp") and not authenticators(user, "totp"):
        choices.append({"url": reverse("mfa_activate_totp"), "icon": "phone", "title": _("Authenticator app"),
                        "text": _("A six-digit code from an app on your phone, such as 1Password or Google "
                                  "Authenticator.")})  # fmt: skip
    if supported("webauthn"):
        choices.append({"url": reverse("mfa_add_webauthn"), "icon": "fingerprint", "title": _("Passkey"),
                        "text": _("Your fingerprint, face or screen lock, or a security key.")})  # fmt: skip
    if not TwoStepSection.can_add(user) or not choices:
        raise Http404
    context = {"title": _("Add authentication method"), "choices": choices, "cancel": section_url("two-step")}
    if in_dialog(request):
        return TemplateResponse(request, ADD_METHOD, context)
    return admin_page(request, "authentication/profile/add_method_page.html", context)


@require_GET
def disconnect(request, pk):
    if not apps.is_installed("allauth.socialaccount"):
        raise Http404
    from allauth.socialaccount.models import SocialAccount

    account = get_object_or_404(SocialAccount, pk=pk, user_id=request.user.pk)
    provider = account.get_provider().name
    return confirm(
        request,
        title=_("Disconnect %(provider)s account") % {"provider": provider},
        notice=_("You can no longer sign in with %(account)s. You can connect it again later.")
        % {"account": account.get_provider_account().to_str()},
        url=reverse("socialaccount_connections"),
        submit=_("Disconnect"),
        section=social_section_of(request, account),
        hidden=[("account", account.pk)],
    )


@require_GET
def sign_out_others(request):
    if not apps.is_installed("allauth.usersessions"):
        raise Http404
    return confirm(
        request,
        title=_("Sign out all other sessions"),
        notice=_("Every other browser and device where you're signed in is signed out. This one stays signed in."),
        url=reverse("usersessions_list"),
        submit=_("Sign out other sessions"),
        section="sessions",
    )


def own_other_session(request, pk):
    if not apps.is_installed("allauth.usersessions"):
        raise Http404
    from allauth.usersessions.models import UserSession

    session = get_object_or_404(UserSession, pk=pk, user_id=request.user.pk)
    if session.is_current():
        raise Http404  # this browser signs out with Sign out
    return session


@require_http_methods(["GET", "POST"])
def sign_out_session(request, pk):
    session = own_other_session(request, pk)
    if request.method == "POST":
        from allauth.usersessions.internal.flows.sessions import end_sessions

        end_sessions(request, [session])
        messages.success(request, _("Session signed out"))
        return HttpResponseRedirect(section_url("sessions"))
    from .profile_links import device_of

    return confirm(
        request,
        title=_("Sign out session"),
        notice=_("%(device)s at %(ip)s is signed out.") % {"device": device_of(session.user_agent),
                                                           "ip": session.ip or _("an unknown address")},
        url=request.get_full_path(),
        submit=_("Sign out"),
        section="sessions",
    )


@require_POST
def default_method(request, kind):
    if kind not in second_factor.SECOND_FACTOR_TYPES or not second_factor.make_default(request.user, kind):
        raise Http404
    messages.success(request, _("Default method changed"))
    return HttpResponseRedirect(section_url("two-step"))
