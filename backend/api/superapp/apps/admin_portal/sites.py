import importlib.util
import logging
from typing import Any

from django.conf import settings
from django.contrib import admin
from django.http import HttpRequest
from django.template.response import TemplateResponse
from django.urls import path
from django.urls.resolvers import URLPattern
from django.utils.functional import Promise
from django_superapp.urls import extend_superapp_admin_urlpatterns
from unfold.settings import get_config
from unfold.sites import UnfoldAdminSite

from .forms import LoginForm
from .sidebar import finish_items, order_groups

logger = logging.getLogger(__name__)


def _resolve_links(value):
    """A copy of a sidebar/tabs config with each lazy `link` (reverse_lazy) turned into its URL string.

    Callables (titles, permissions, link callbacks) are kept as they are.
    """
    if isinstance(value, dict):
        return {
            key: str(item) if key == 'link' and isinstance(item, Promise) else _resolve_links(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_resolve_links(item) for item in value]
    return value


class SuperAppAdminSite(UnfoldAdminSite):
    login_form = LoginForm
    # The home page shows the dashboard of unfold's DASHBOARD_CALLBACK in the theme's page (ui/portal/index.html).
    index_template = "ui/portal/index.html"

    # Unfold resolves every lazy sidebar and tab link again for every navigation item on every
    # page (~850 reverse() calls per page); the URLs never change, so resolve them once.
    RESOLVED_CONFIG_KEYS = ('SIDEBAR', 'TABS')

    def _get_config(self, key: str, *args):
        if key not in self.RESOLVED_CONFIG_KEYS:
            return super()._get_config(key, *args)
        # Kept per settings object, so a changed UNFOLD setting (override_settings in tests) is resolved anew.
        source = getattr(settings, self.settings_name or "UNFOLD", None)
        built_from, resolved = self.__dict__.get('_resolved_config', (None, None))
        if resolved is None or built_from is not source:
            resolved = {}
            self.__dict__['_resolved_config'] = (source, resolved)
        if key not in resolved:
            resolved[key] = _resolve_links(get_config(self.settings_name).get(key))
        value = resolved[key]
        return self._get_value(value, *args) if value else None

    def get_urls(self):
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

        return generator

    def get_sidebar_list(self, request: HttpRequest) -> list[dict[str, Any]]:
        super_sidebar_list = super().get_sidebar_list(request)
        # Do not display groups which are empty or the items permissions are false. Entries made with the sidebar
        # builder (sidebar.py) are put in their order and get their counts, only for the items the user may see.
        sidebar_list = []
        for sidebar in super_sidebar_list:
            sidebar_items = finish_items(request, self._allowed_sidebar_items(request, sidebar.get("items", [])))
            if sidebar_items:
                sidebar_list.append({**sidebar, "items": [_with_children(item) for item in sidebar_items]})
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


def _with_children(item: dict[str, Any]) -> dict[str, Any]:
    """The theme's sidebar (admin/nav_sidebar.html) shows an item's sub-items (unfold's ``items``) under it while
    it or one of them is the current page: ``ui_children`` and ``ui_open``."""
    children = [child for child in item.get("items") or [] if isinstance(child, dict)]
    return {
        **item,
        "ui_children": children,
        "ui_open": bool(item.get("active")) or any(child.get("active") for child in children),
    }


superapp_admin_site = SuperAppAdminSite()

if importlib.util.find_spec("allauth"):
    from allauth.account.decorators import secure_admin_login

    admin.autodiscover()
    admin.site.login = secure_admin_login(admin.site.login)
    superapp_admin_site.login = secure_admin_login(superapp_admin_site.login)
