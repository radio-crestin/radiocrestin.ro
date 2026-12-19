"""Admin actions that change something run only on POST.

Unfold renders list, detail and row actions as links, so an action runs on the GET that follows
one. A link on another page (an intranet page, a note, a chat message) can then make a signed-in
admin run an action without meaning to. With the guard on, every list, detail and row action of a
SuperAppModelAdmin runs only on a POST, which Django checks for its CSRF token:

- an action with a dialog (Unfold's ``ActionDialog``) shows its form on GET and acts on the form's
  POST, as before;
- an action marked ``@shows_own_page`` keeps working on GET: use it for actions that only open a
  page or redirect to one (a preview, a log view, an external UI);
- every other action answers a GET with a confirmation page whose button POSTs the action.

Any other method gets 405. The guard is on for every SuperAppModelAdmin; an admin can opt out with
``post_only_actions = False``, and set ``action_confirm_template`` for its own confirmation page.

The guard finds the action URLs through Unfold's private ``_get_base_actions_*`` methods and
recognises them by Unfold's wrapper (URL name = action name, callback wrapping the action method).
If an Unfold upgrade changes either, it fails closed: building the admin URLs raises
``ImproperlyConfigured`` and the system check ``admin_portal.E001`` reports the admin, instead of
leaving the action URLs unguarded. Keep django-unfold at the version requirements.txt pins.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import update_wrapper
from typing import Any, TypeVar

from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseNotAllowed
from django.template.response import TemplateResponse
from django.urls import URLPattern, reverse
from django.utils.translation import gettext as _
from unfold.enums import ActionVariant

F = TypeVar("F")
SAFE_METHODS = ("GET", "HEAD")
ACTION_KINDS = ("list", "detail", "row")
# Unfold's private API the guard relies on (unfold 0.112). Checked when the guard is on, see post_only_action_problems.
REQUIRED_UNFOLD_METHODS = (
    *(f"_get_base_actions_{kind}" for kind in ACTION_KINDS),
    "_filter_unfold_actions_by_permissions",
)


def shows_own_page(func: F) -> F:
    """Mark an action whose GET only shows a page (or redirects to one) and changes nothing.

    Put it above ``@action(...)``. The action stays a plain link when POST-only actions are on, and the audit trail
    doesn't record it::

        @shows_own_page
        @action(description=_("Open Dev UI"), url_path="open-dev-ui")
        def open_dev_ui(self, request, object_id): ...
    """
    func.shows_own_page = True  # type: ignore[attr-defined]
    return func


def runs_on_post(method: Any) -> bool:
    """Whether an action must be POSTed: it has no dialog and no page of its own."""
    return not getattr(method, "dialog", None) and not getattr(method, "shows_own_page", False)


class PostOnlyActionsMixin:
    """Guards Unfold's action URLs of a ModelAdmin (see the module docstring)."""

    # False: this admin's actions run on a GET as Unfold has them.
    post_only_actions: bool = True
    action_confirm_template = "admin_portal/action_confirm.html"

    def post_only_actions_enabled(self) -> bool:
        return bool(self.post_only_actions)

    def get_urls(self) -> list[Any]:
        urls: list[Any] = super().get_urls()  # type: ignore[misc]
        if not self.post_only_actions_enabled():
            return urls
        guarded, problems = self._guard_action_urls(urls)
        if problems:
            # Fail closed: serving these URLs unguarded would let a plain GET run the actions.
            raise ImproperlyConfigured(" ".join(problems))
        return guarded

    def post_only_action_problems(self) -> list[str]:
        """Why the guard can't cover every action of this admin; empty when it is off or works.

        Used by the ``admin_portal.E001`` system check.
        """
        if not self.post_only_actions_enabled():
            return []
        return self._guard_action_urls(super().get_urls())[1]  # type: ignore[misc]

    def _guard_action_urls(self, urls: list[Any]) -> tuple[list[Any], list[str]]:
        """The URLs with every action that must be POSTed wrapped, and the problems found."""
        label = f"{type(self).__name__} ({self.model._meta.label})"  # type: ignore[attr-defined]
        missing = [name for name in REQUIRED_UNFOLD_METHODS if not callable(getattr(self, name, None))]
        if missing:
            return urls, [
                f"{label}: POST-only actions are on, but unfold has no {', '.join(missing)} (private API "
                "the guard relies on; supported: django-unfold 0.112). The action URLs can't be guarded."
            ]
        actions = {
            action.action_name: action
            for kind in ACTION_KINDS
            for action in getattr(self, f"_get_base_actions_{kind}")()
            if runs_on_post(action.method)
        }
        guarded = []
        covered = set()
        for url in urls:
            action = actions.get(getattr(url, "name", None) or "")
            # Only Unfold's own action URL (it wraps the action method), not a custom page an admin
            # registers under the same name.
            if (
                isinstance(url, URLPattern)
                and action is not None
                and getattr(url.callback, "__wrapped__", None) == action.method
            ):
                view = self._post_only(url.callback, action)
                guarded.append(URLPattern(url.pattern, view, url.default_args, url.name))
                covered.add(action.action_name)
            else:
                guarded.append(url)
        unguarded = sorted(set(actions) - covered)
        if unguarded:
            return urls, [
                f"{label}: POST-only actions are on, but no URL built by unfold was found for "
                f"{', '.join(unguarded)} (expected a URL named after the action whose view wraps the action "
                "method; supported: django-unfold 0.112). These actions can't be guarded."
            ]
        return guarded, []

    def _post_only(self, view: Callable[..., HttpResponse], action: Any) -> Callable[..., HttpResponse]:
        confirm = self.admin_site.admin_view(  # type: ignore[attr-defined]
            lambda request, *args, **kwargs: self.action_confirm_view(request, action, **kwargs)
        )

        def guarded(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            if request.method == "POST":
                return view(request, *args, **kwargs)
            if request.method in SAFE_METHODS:
                return confirm(request, *args, **kwargs)
            return HttpResponseNotAllowed(["GET", "POST"])

        update_wrapper(guarded, view)
        guarded.post_only = True  # type: ignore[attr-defined]
        return guarded

    def action_confirm_view(self, request: HttpRequest, action: Any, **kwargs: Any) -> HttpResponse:
        """The action in words and one button that POSTs it with the CSRF token.

        Only for users who may run the action, on a record that exists.
        """
        object_id = kwargs.get("object_id")
        allowed = self._filter_unfold_actions_by_permissions(request, [action], object_id)  # type: ignore[attr-defined]
        if not allowed:
            raise PermissionDenied
        opts = self.model._meta  # type: ignore[attr-defined]
        site = self.admin_site.name  # type: ignore[attr-defined]
        back = reverse(f"{site}:{opts.app_label}_{opts.model_name}_changelist")
        obj = None
        if object_id is not None:
            obj = self.get_object(request, str(object_id))  # type: ignore[attr-defined]
            if obj is None:
                raise Http404
            back = reverse(f"{site}:{opts.app_label}_{opts.model_name}_change", args=[obj.pk])
        title = str(action.description)
        context = {
            **self.admin_site.each_context(request),  # type: ignore[attr-defined]
            "title": title,
            "subtitle": str(obj) if obj is not None else None,
            "opts": opts,
            "original": obj,
            "object": obj,
            "back": back,
            "danger": getattr(action, "variant", None) == ActionVariant.DANGER,
            "question": _("Run “%(action)s” now?") % {"action": title},
        }
        return TemplateResponse(request, self.action_confirm_template, context)
