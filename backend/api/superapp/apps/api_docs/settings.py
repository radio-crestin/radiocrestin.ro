from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

SIDEBAR_GROUP = "administration"
PERMISSION = "superapp.apps.api_docs.permissions.may_view_request"  # an import path: unfold calls it with the request


def extend_superapp_settings(main_settings):
    main_settings["INSTALLED_APPS"] += ["superapp.apps.api_docs"]

    # The project names the group (or None: no sidebar item) in its own settings, before the apps run.
    group = main_settings.get("SUPERAPP_API_DOCS_SIDEBAR_GROUP", SIDEBAR_GROUP)
    if not group:
        return
    item = {
        "title": _("API documentation"),
        "icon": "api",
        "link": reverse_lazy("admin:api_docs"),
        "permission": PERMISSION,
    }
    try:
        from superapp.apps.admin_portal.sidebar import add_sidebar_item, register_sidebar_group
    except ImportError:  # admin-portal before its sidebar builder: a group of its own, appended
        main_settings.setdefault("UNFOLD", {}).setdefault("SIDEBAR", {}).setdefault("navigation", []).append(
            {"title": _("Administration"), "items": [item]}
        )
        return
    if group == SIDEBAR_GROUP:
        # Declared with the same title and order by every component that uses it; the project's
        # SUPERAPP_SIDEBAR_GROUPS wins over this.
        register_sidebar_group(main_settings, SIDEBAR_GROUP, _("Administration"), order=900)
    add_sidebar_item(main_settings, group, item, order=90)
