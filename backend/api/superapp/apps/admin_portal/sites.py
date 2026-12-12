import logging
from typing import Any

from django.apps import apps
from django.conf import settings
from django.contrib import admin
from django.http import HttpRequest
from django.template.response import TemplateResponse
from django.urls import path
from django.urls.resolvers import URLPattern
from django.utils.functional import Promise
from django.utils.html import strip_tags
from django_superapp.urls import extend_superapp_admin_urlpatterns
from unfold.settings import get_config
from unfold.sites import UnfoldAdminSite

from .forms import LoginForm
from .sidebar import finish_items, order_groups
from .templatetags.ui import ui_dom_id

logger = logging.getLogger(__name__)


def _resolve_links(value):
    """A copy of a sidebar/tabs config with each lazy `link` (reverse_lazy) turned into its URL string.

    Callables (titles, permissions, link callbacks) are kept as they are.
    """
    if isinstance(value, dict):
        return {
            key: str(item) if key == "link" and isinstance(item, Promise) else _resolve_links(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_resolve_links(item) for item in value]
    return value


class SuperAppAdminSite(UnfoldAdminSite):
    login_form = LoginForm
    # The theme's sign-in page: a card on a soft page (themes/base/templates/admin_portal/login.html).
    login_template = "admin_portal/login.html"
    # The home page shows the dashboard of unfold's DASHBOARD_CALLBACK in the theme's page (ui/portal/index.html).
    index_template = "ui/portal/index.html"

    # Unfold resolves every lazy sidebar and tab link again for every navigation item on every
    # page (~850 reverse() calls per page); the URLs never change, so resolve them once.
    RESOLVED_CONFIG_KEYS = ("SIDEBAR", "TABS")

    def _get_config(self, key: str, *args):
        if key not in self.RESOLVED_CONFIG_KEYS:
            return super()._get_config(key, *args)
        # Kept per settings object, so a changed UNFOLD setting (override_settings in tests) is resolved anew.
        source = getattr(settings, self.settings_name or "UNFOLD", None)
        built_from, resolved = self.__dict__.get("_resolved_config", (None, None))
        if resolved is None or built_from is not source:
            resolved = {}
            self.__dict__["_resolved_config"] = (source, resolved)
        if key not in resolved:
            resolved[key] = _resolve_links(get_config(self.settings_name).get(key))
        value = resolved[key]
        return self._get_value(value, *args) if value else None

    def _get_account_links(self, request: HttpRequest) -> list[dict[str, Any]]:
        # Added by radio-crestin: unfold keeps only an account link's title and link; the theme's account menu also
        # reads "icon" and "dialog" (opens the page in the theme's dialog, e.g. the password change). Upstream candidate.
        navigation = self._get_value(get_config(self.settings_name)["ACCOUNT"].get("navigation"), request) or []
        links = super()._get_account_links(request)
        for link, item in zip(links, navigation):
            link.update({key: item[key] for key in ("icon", "dialog") if key in item})
        return links

    def each_context(self, request: HttpRequest) -> dict[str, Any]:
        context = super().each_context(request)
        if not context.get("site_favicons"):  # the project named none: the site's mark (ui/favicon.py)
            from .ui.favicon import default_favicons

            context["site_favicons"] = default_favicons()
        return context

    def autocomplete_view(self, request: HttpRequest) -> Any:
        """The admin's autocomplete (`admin:autocomplete`, behind admin_view like every admin page: signed-in staff),
        with a ChainedForeignKey's declared filters (autocomplete/views.py)."""
        from .autocomplete import SmartSelectAutocompleteJsonView

        return SmartSelectAutocompleteJsonView.as_view(admin_site=self)(request)

    def get_urls(self):
        """The admin's URLs, after every mini app's ``extend_superapp_admin_urlpatterns(main_admin_urlpatterns)``
        (its urls.py). An app adds either ready-made ``URLPattern`` objects, used as they are (``ui_page`` in
        ui/views.py makes one with the sign-in and the page's permission checked: the way for a new page), or
        ``{"path", "view", "name"}`` dicts, wrapped by ``custom_admin_page`` (signed in, staff)."""
        logger.debug("Building admin URL patterns")
        main_admin_urlpatterns = []
        from ... import apps as superapp_apps

        extend_superapp_admin_urlpatterns(main_admin_urlpatterns, superapp_apps)

        urlpatterns = []
        for item in main_admin_urlpatterns:
            if isinstance(item, URLPattern):
                # Item is already a URLPattern, use it directly
                logger.debug("Adding URLPattern directly: %s", item.name)
                urlpatterns.append(item)
            elif isinstance(item, dict):
                # Item is a dictionary with path, view, and optional name
                logger.debug("Creating custom admin page for path: %s", item.get("path"))
                urlpatterns.append(path(item["path"], self.custom_admin_page(item["view"]), name=item.get("name")))
            else:
                logger.warning("Unknown item type in admin urlpatterns: %s", type(item))

        urlpatterns += super().get_urls()
        logger.debug("Admin URL patterns built successfully with %d patterns", len(urlpatterns))
        return urlpatterns

    def custom_admin_page(self, view):
        """A dict entry's class-based ``view`` as an admin page: called as ``view.as_view()(request, context)``, the
        context (the admin's ``each_context``, ``app_list``, ``title``) its first argument after the request. Behind
        ``admin_view`` like every admin page: only signed-in staff reach it, the rest go to the sign-in page. A view
        that needs a narrower permission still checks it itself; a page for everyone doesn't belong in the admin."""

        def generator(request: HttpRequest, extra_context: dict[str, Any] | None = None, **kwargs) -> TemplateResponse:
            app_list = self.get_app_list(request)

            context = {
                **self.each_context(request),
                "title": self.index_title,
                "subtitle": None,
                "app_list": app_list,
                "index": True,
                **(extra_context or {}),
            }

            request.current_app = self.name

            view_instance = view.as_view()
            return view_instance(request, context, **kwargs)

        return self.admin_view(generator)

    def get_sidebar_list(self, request: HttpRequest) -> list[dict[str, Any]]:
        """The sidebar, built once per request and site: the page's shell and the search palette both read it, and
        building it runs the items' permission checks and counts (queries). Kept on the request only, never in a
        shared cache, so nothing of one request or tenant reaches another."""
        memo = request.__dict__.setdefault("_ui_sidebar_lists", {})
        if self.name not in memo:
            memo[self.name] = self._build_sidebar_list(request)
        return memo[self.name]

    def _build_sidebar_list(self, request: HttpRequest) -> list[dict[str, Any]]:
        super_sidebar_list = super().get_sidebar_list(request)
        # Do not display groups which are empty or the items permissions are false. Entries made with the sidebar
        # builder (sidebar.py) are put in their order and get their counts, only for the items the user may see.
        sidebar_list = []
        for sidebar in super_sidebar_list:
            sidebar_items = finish_items(request, self._allowed_sidebar_items(request, sidebar.get("items", [])))
            if sidebar_items:
                kept_open = _open_groups(request)
                sidebar_list.append({**sidebar, "items": [_with_children(item, kept_open) for item in sidebar_items]})
        return order_groups(sidebar_list)

    def _allowed_sidebar_items(self, request: HttpRequest, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The items the user may see, with callable titles called with the request.

        Nested items (unfold's sidebar subnavigation, ``"items"`` inside an item) get the same treatment.
        """
        allowed = []
        for item in items:
            # unfold has already evaluated the permission (a callable or an import path) into has_permission.
            if "has_permission" in item:
                permitted = item["has_permission"]
            else:
                permitted = item.get("permission", lambda x: True)(request)
            if not permitted:
                continue
            item = {**item, "title": item["title"](request) if callable(item.get("title")) else item.get("title")}
            if item.get("items"):
                item["items"] = self._allowed_sidebar_items(request, item["items"])
            allowed.append(item)
        return allowed


NAV_OPEN_COOKIE = "ui_nav_open"  # the sidebar groups open on the person's screen, "."-separated (shell.js)


def _open_groups(request: HttpRequest) -> set[str]:
    """The sidebar groups the person had open: shell.js keeps the cookie in step with the screen, so the next page
    draws them open at once, never closed and then opened once its script runs."""
    return set(request.COOKIES.get(NAV_OPEN_COOKIE, "").split(".")[:50]) - {""}


def _with_children(item: dict[str, Any], kept_open: set[str]) -> dict[str, Any]:
    """The theme's sidebar (admin/nav_sidebar.html) shows an item's sub-items (unfold's ``items``) under it while
    it or one of them is the current page, or the person left it open: ``ui_children``, ``ui_tree_id``,
    ``ui_current`` and ``ui_open``."""
    children = [child for child in item.get("items") or [] if isinstance(child, dict)]
    tree_id = ui_dom_id(strip_tags(str(item.get("title", ""))))
    current = bool(item.get("active")) or any(child.get("active") for child in children)
    return {
        **item,
        "ui_children": children,
        "ui_tree_id": tree_id,
        "ui_current": current,
        "ui_open": current or tree_id in kept_open,
    }


superapp_admin_site = SuperAppAdminSite()

# The admin's sign-in goes through allauth's (its rate limits, second factor) when allauth's accounts are installed: the
# app, not only the package, which a host's environment may hold for an app it leaves out (the example's test runs).
if apps.is_installed("allauth.account"):
    from allauth.account.decorators import secure_admin_login

    admin.autodiscover()
    admin.site.login = secure_admin_login(admin.site.login)
    superapp_admin_site.login = secure_admin_login(superapp_admin_site.login)
