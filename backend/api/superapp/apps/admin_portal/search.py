"""The search palette's extra results (unfold's command search, Cmd/Ctrl+K): ``UNFOLD["COMMAND"]["search_callback"]``.

Unfold itself already finds the models whose name (or app name) matches, among those the user may see, and with
``UNFOLD["COMMAND"]["search_models"]`` the records of their admins. This callback adds, for what the user may open:

- the sidebar's pages (also sub-items), by title, except those that only repeat a model unfold lists already;
- "New <model>" for models the user may add;
- the list actions (unfold ``actions_list``) of the models the user may view, filtered by unfold's action permissions.

An action is never run from the palette. Its result links to the action itself only when following the link can't
run it: the action has a dialog or a page of its own, or the POST-only guard answers a GET with a confirmation page.
Otherwise it links to the list where the action's button is.

Unfold caches each user's results per term for five minutes, so a permission change shows up there with that delay.
"""

from __future__ import annotations

from html import unescape
from typing import Any

from django.contrib.admin import AdminSite
from django.http import HttpRequest
from django.urls import NoReverseMatch, reverse
from django.utils.html import strip_tags
from django.utils.translation import gettext as _
from unfold.dataclasses import SearchResult

from .post_actions import runs_on_post

LIMIT = 30


def _site() -> AdminSite:
    from .sites import superapp_admin_site

    return superapp_admin_site


def _text(value: Any) -> str:
    """A title as plain text: sidebar titles may hold HTML (unfold renders them as such) or be escaped already."""
    return unescape(strip_tags(str(value or ""))).strip()


def _models_unfold_lists(site: AdminSite, request: HttpRequest, term: str) -> set[str]:
    """The changelist URLs unfold's own model search returns for this term (same rule as its ``_search_apps``)."""
    urls = set()
    for app in site.get_app_list(request):
        app_hit = term in str(app["name"]).lower()
        for model in app["models"]:
            if model.get("admin_url") and (app_hit or term in str(model["name"]).lower()):
                urls.add(str(model["admin_url"]))
    return urls


def _pages(site: AdminSite, request: HttpRequest, term: str, skip: set[str]) -> list[SearchResult]:
    found = []

    def walk(items: list[dict[str, Any]], parent: str) -> None:
        for item in items:
            if item.get("has_permission") is False:
                continue  # SuperAppAdminSite drops these already; another unfold site may not
            title = _text(item.get("title"))
            link = str(item.get("link_callback") or item.get("link") or "")
            children = item.get("items") if isinstance(item.get("items"), list) else []
            if title and link and link != "#" and link not in skip and term in title.lower():
                found.append(SearchResult(title=title, description=parent, link=link, icon=item.get("icon") or "link"))
            walk(children, title or parent)

    for group in site.get_sidebar_list(request):
        walk(group.get("items", []), _text(group.get("title")) or _("Pages"))
    return found


def _admin_url(site: AdminSite, opts: Any, view: str) -> str:
    return reverse(f"{site.name}:{opts.app_label}_{opts.model_name}_{view}")


def _models_and_actions(site: AdminSite, request: HttpRequest, term: str) -> list[SearchResult]:
    adds, actions = [], []
    for model, model_admin in site._registry.items():
        opts = model._meta
        if not model_admin.has_module_permission(request) or not model_admin.has_view_permission(request):
            continue
        name, plural = str(opts.verbose_name), str(opts.verbose_name_plural)
        model_hit = term in name.lower() or term in plural.lower()
        try:
            changelist = _admin_url(site, opts, "changelist")
        except NoReverseMatch:
            continue
        if model_hit and model_admin.has_add_permission(request):
            try:
                adds.append(
                    SearchResult(
                        title=_("New %(model)s") % {"model": name},
                        description=plural.capitalize(),
                        link=_admin_url(site, opts, "add"),
                        icon="add",
                    )
                )
            except NoReverseMatch:
                pass
        get_actions = getattr(model_admin, "get_actions_list", None)
        if get_actions is None:
            continue
        guarded = getattr(model_admin, "post_only_actions_enabled", lambda: False)()
        for action in get_actions(request):
            title = _text(action.description)
            if not title or not (model_hit or term in title.lower()):
                continue
            link = changelist
            if guarded or not runs_on_post(action.method):
                try:
                    link = reverse(f"{site.name}:{action.action_name}")
                except NoReverseMatch:
                    pass
            actions.append(
                SearchResult(title=title, description=plural.capitalize(), link=link, icon=action.icon or "bolt")
            )
    return adds + actions


def search_callback(request: HttpRequest, search_term: str) -> list[SearchResult]:
    """Pages, "New ..." and list actions matching ``search_term``, for what the user may open; at most ``LIMIT``."""
    term = (search_term or "").strip().lower()
    user = getattr(request, "user", None)
    if not term or user is None or not user.is_active or not user.is_staff:
        return []
    site = _site()
    results = _pages(site, request, term, _models_unfold_lists(site, request, term))
    seen = {(result.title, result.link) for result in results}
    for result in _models_and_actions(site, request, term):
        if (result.title, result.link) not in seen:
            results.append(result)
            seen.add((result.title, result.link))
    return results[:LIMIT]


def suggestions(request: HttpRequest) -> list[SearchResult]:
    """Before anything is typed (the admin theme's palette): the sidebar's pages the user may open."""
    user = getattr(request, "user", None)
    if user is None or not user.is_active or not user.is_staff:
        return []
    return _pages(_site(), request, "", set())[:LIMIT]
