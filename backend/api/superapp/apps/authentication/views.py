from allauth.mfa.adapter import get_adapter as get_mfa_adapter
from allauth.mfa.webauthn.views import RemoveWebAuthnView
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.http import HttpResponseRedirect
from django.shortcuts import redirect, render, resolve_url
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from . import invites, second_factor, sessions


class RemovePasskeyView(RemoveWebAuthnView):
    """allauth's "remove passkey" page, asking the MFA adapter first like allauth's TOTP form does.

    allauth checks ``can_delete_authenticator`` before turning off the authenticator app but not before removing a
    passkey, so an account that must keep a second factor could remove its last passkey.
    """

    def form_valid(self, form):
        adapter = get_mfa_adapter()
        if not adapter.can_delete_authenticator(self.get_object()):
            messages.error(self.request, adapter.error_messages["cannot_delete_authenticator"])
            return HttpResponseRedirect(self.get_success_url())
        return super().form_valid(form)


remove_passkey = RemovePasskeyView.as_view()


@require_http_methods(["GET"])
@never_cache
@login_required
def second_factor_continue(request):
    """The second-factor pages' "Continue": where the held sign-in was headed when that is a page of this site, else
    the page after a sign-in (second_factor.continue_url). Without a second factor yet, back to the setup."""
    if second_factor.second_factor_required(request.user) and not second_factor.has_second_factor(request.user):
        return redirect("mfa_index")
    return HttpResponseRedirect(second_factor.continue_url(request, pop=True))


def _no_token_leaks(response):
    # same-origin: the token never goes to another site in a Referer, while the browser still sends the Origin
    # header Django's CSRF check needs (with no-referrer it posts "Origin: null" and "Continue" is refused).
    response["Referrer-Policy"] = "same-origin"
    response["Cache-Control"] = "no-store"
    return response


@require_http_methods(["GET", "POST"])
@never_cache
def invite_accept(request, token):
    """The mailed link.

    GET only shows a "Continue" button: mail scanners that open links must not use the invite up. The POST swaps
    the token for a session value and makes the token itself worthless (its hash is replaced), then redirects to a
    URL without it: a token seen in an access log or a Referer header no longer opens anything.
    """
    invite = invites.find_by_token(token)
    if request.method == "GET":
        context = {"invite": invite, "step": "continue"}
        return _no_token_leaks(render(request, "account/superapp_invite.html", context, status=200 if invite else 400))
    request.session.pop(invites.SESSION_KEY, None)
    if invite is not None and invites.claim(invite, token):
        request.session[invites.SESSION_KEY] = invite.pk
    return _no_token_leaks(redirect("superapp_invite"))


@never_cache
@sensitive_post_parameters("new_password1", "new_password2")
def invite_set_password(request):
    invite = invites.find_by_id(request.session.get(invites.SESSION_KEY))
    if invite is None:
        request.session.pop(invites.SESSION_KEY, None)
        return _no_token_leaks(render(request, "account/superapp_invite.html", {"invite": None}, status=400))
    form = SetPasswordForm(invite.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        accepted = invites.accept(invite, form)
        request.session.pop(invites.SESSION_KEY, None)
        if accepted:
            messages.success(request, _("Your password is set. Sign in with your email address and new password."))
            return redirect(resolve_url(settings.LOGIN_URL))
        return _no_token_leaks(render(request, "account/superapp_invite.html", {"invite": None}, status=400))
    return _no_token_leaks(render(request, "account/superapp_invite.html", {"invite": invite, "form": form}))


def _duration(seconds):
    """``seconds`` in words: whole hours when they divide evenly, else minutes."""
    if seconds % 3600 == 0:
        hours = seconds // 3600
        return ngettext("%(count)d hour", "%(count)d hours", hours) % {"count": hours}
    minutes = max(1, seconds // 60)
    return ngettext("%(count)d minute", "%(count)d minutes", minutes) % {"count": minutes}


@never_cache
@login_required
def sessions_not_tracked(request):
    """Account › Sessions when allauth.usersessions is not installed (signed cookie sessions, see settings.py).

    The server keeps no list of signed-in browsers then, so the page explains that and what does end a session,
    instead of a 404 behind every link to "usersessions_list".
    """
    idle, absolute = sessions.idle_seconds(), sessions.absolute_seconds()
    context = {"idle": _duration(idle) if idle else "", "absolute": _duration(absolute) if absolute else ""}
    return render(request, "usersessions/superapp_sessions_not_tracked.html", context)
