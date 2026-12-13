"""Sidebar builder: apps add their entries from their own ``settings.py``, into groups whose order is fixed.

    from superapp.apps.admin_portal.sidebar import add_sidebar_item, allowed, register_sidebar_group

    def extend_superapp_settings(main_settings):
        register_sidebar_group(main_settings, "reports", _("Reports"), order=20)
        add_sidebar_item(main_settings, "reports", {
            "title": _("Open invoices"),
            "icon": "receipt",
            "link": reverse_lazy("admin:billing_invoice_changelist"),
            "permission": "billing.view_invoice",       # or a list (all required), or a callable(request)
            "count": "billing.sidebar.open_invoices",  # or a callable(request) -> int | str | None
        }, order=10)
        add_sidebar_item(main_settings, "reports", {
            "title": _("Exports"),
            "items": [                                   # sub-items; the parent needs no link
                {"title": _("Daily"), "link": "/portal/exports/daily/", "permission": allowed("billing.export")},
            ],
        }, order=20)

Both write into ``UNFOLD["SIDEBAR"]["navigation"]``, so they work next to apps that append whole groups there
(``main_settings.setdefault("UNFOLD", {})...append(...)``) and whether the app's settings run before or after
admin_portal's. Apps append, never assign ``UNFOLD``, its ``SIDEBAR`` or ``navigation``: that drops what the project
and the apps before them added. The order is applied per request (``SuperAppAdminSite.get_sidebar_list``): groups by
their ``order``, items by theirs, ties broken by the group key and the item's link, so the result never depends on
the order the apps load in. Groups appended the old way have no ``order`` and count as ``UNORDERED_GROUP``; among
themselves they keep the order they were appended in. A project that only appends sees no change.

The project names, orders or renames groups in its own settings, which run before the apps' and win over what they
declare: ``SUPERAPP_SIDEBAR_GROUPS = [{"key": "reports", "title": _("Reports"), "order": 5}]`` (unfold's group options,
``separator`` or ``collapsible``, may be given there too).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from typing import Any

from django.http import HttpRequest
from django.utils.functional import Promise
from django.utils.html import conditional_escape
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)

# Group order of a group declared without one, and of groups appended the old way (no "order" key): declare a group
# with a smaller order to put it before those, a larger one to put it after them.
DEFAULT_GROUP_ORDER = 500
UNORDERED_GROUP = 500
# A group nobody declared (add_sidebar_item with an unknown key): after the declared ones.
UNDECLARED_GROUP = 1000
DEFAULT_ITEM_ORDER = 100
# Marks the groups and items made here; they get the request-time treatment (order, count, escaped title).
BUILDER_KEY = "_superapp_sidebar"
# A parent item without a link of its own: unfold needs one to show the item, and opens the sub-items on click.
TOGGLE_LINK = "#"


def allowed(*permissions: str) -> Callable[[HttpRequest], bool]:
    """A sidebar ``permission`` callable: shown only to users holding every one of these Django permissions."""

    def check(request: HttpRequest) -> bool:
        user = getattr(request, "user", None)
        return bool(user is not None and user.has_perms(permissions))

    check.permissions = permissions  # type: ignore[attr-defined]
    return check


def _permission(value: Any) -> Any:
    """``permission`` as unfold takes it: a Django permission name ("app_label.codename", exactly one dot) or a list
    of them becomes an ``allowed(...)`` callable; callables and import paths stay as they are."""
    if isinstance(value, str) and value.count(".") == 1:
        return allowed(value)
    if isinstance(value, list | tuple | set | frozenset):
        return allowed(*value)
    return value


def _sidebar(main_settings: dict[str, Any]) -> list[dict[str, Any]]:
    unfold = main_settings.setdefault("UNFOLD", {})
    return unfold.setdefault("SIDEBAR", {}).setdefault("navigation", [])


def _declared(main_settings: dict[str, Any], key: str) -> dict[str, Any] | None:
    """The group as the project declares it in ``SUPERAPP_SIDEBAR_GROUPS`` (list of dicts with "key"), if it does."""
    for group in main_settings.get("SUPERAPP_SIDEBAR_GROUPS") or ():
        if group.get("key") == key:
            return group
    return None


def _group(main_settings: dict[str, Any], key: str) -> dict[str, Any]:
    navigation = _sidebar(main_settings)
    for group in navigation:
        if group.get(BUILDER_KEY) and group.get("key") == key:
            return group
    declared = _declared(main_settings, key)
    if declared is not None:
        group = {"title": "", "order": DEFAULT_GROUP_ORDER, **declared, "items": []}
    else:
        group = {"title": key.replace("_", " ").capitalize(), "order": UNDECLARED_GROUP, "key": key, "items": []}
    group[BUILDER_KEY] = True
    navigation.append(group)
    return group


def register_sidebar_group(
    main_settings: dict[str, Any], key: str, title: Any = "", *, order: int = DEFAULT_GROUP_ORDER, **options: Any
) -> dict[str, Any]:
    """Declare (or re-declare) the group ``key``: its title, its place and unfold's group options
    (``separator``, ``collapsible``, ``badge``). An empty title gives a group without heading.

    The project's ``SUPERAPP_SIDEBAR_GROUPS`` wins over what an app declares, so a project can reorder or rename
    the groups its apps bring without editing them.
    """
    group = _group(main_settings, key)
    if _declared(main_settings, key) is None:
        group.update({"title": title, "order": order, **options})
    return group


def _item(item: dict[str, Any], order: int | None) -> dict[str, Any]:
    made = {**item, BUILDER_KEY: True}
    if order is not None:
        made["order"] = order
    made.setdefault("order", DEFAULT_ITEM_ORDER)
    if "permission" in made:
        made["permission"] = _permission(made["permission"])
    children = made.get("items")
    if children:
        made["items"] = [_item(child, None) for child in children]
        # A parent's own link may be lazy (reverse_lazy): never resolve it here, before the URLs load.
        if not isinstance(made.get("link"), Promise) and not made.get("link"):
            made["link"] = TOGGLE_LINK
    return made


def add_sidebar_item(
    main_settings: dict[str, Any], group: str, item: dict[str, Any], order: int = DEFAULT_ITEM_ORDER
) -> dict[str, Any]:
    """Add ``item`` to the sidebar group ``group`` at ``order`` (smaller first).

    ``item`` takes unfold's keys (title, icon, link, permission, active, badge, link_attrs, items) plus ``count``: a
    callable(request) or an import path returning a number or short text shown as the item's badge (0, None or ""
    show none; an error is logged and shows none). ``count`` runs on every admin page, only for the items the user
    may see: keep it to one indexed count. ``permission`` may be a Django permission name ("app_label.codename",
    exactly one dot) or a list of them (all required); any other text is an import path to unfold, so pass a
    callable for anything else. ``items`` are sub-items, shown under the item when it is clicked; they need no link
    on the parent. ``title`` may be a callable(request); it is shown as text (escaped): wrap it in ``format_html`` or
    ``mark_safe`` yourself to show HTML. ``shortcut``: the key after "g" that opens the item (else one from its words).
    A group that was never declared is created after the declared ones, titled after its key.
    """
    made = _item(item, order)
    _group(main_settings, group)["items"].append(made)
    return made


# ---------------------------------------------------------------------------------------------------------------------
# Per request (SuperAppAdminSite.get_sidebar_list), after unfold evaluated permissions, links and active states.


def _link_text(item: dict[str, Any]) -> str:
    link = item.get("link_callback") or item.get("link") or ""
    try:
        return str(link)
    except Exception:  # noqa: BLE001 - a link that can't be resolved only loses its tie-break
        return ""


def _count(request: HttpRequest, item: dict[str, Any]) -> str:
    """The item's ``count`` as badge text; empty when there is none, it is zero, or it failed."""
    count = item.get("count")
    if count is None:
        return ""
    try:
        if isinstance(count, str):
            count = import_string(count)
        value = count(request)
    except Exception:  # noqa: BLE001 - a broken count must never break the sidebar
        logger.warning("Sidebar count of %r failed", str(item.get("title", "")), exc_info=True)
        return ""
    if value in (None, "", 0):
        return ""
    return str(value)


def finish_items(request: HttpRequest, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Builder items in their order with their count and an escaped title; others are left as they are."""
    finished = []
    for item in items:
        if not item.get(BUILDER_KEY):
            finished.append(item)
            continue
        item = dict(item)
        # unfold renders sidebar titles with |safe; ours are text unless the app marked them safe itself.
        item["title"] = conditional_escape(item.get("title") or "")
        if isinstance(item.get("items"), list):
            item["items"] = finish_items(request, item["items"])
            if item.get("link") == TOGGLE_LINK and not item["items"]:
                continue  # a toggle whose sub-items are all hidden
        count = _count(request, item)
        if count:
            item["badge"] = count
            item.pop("badge_callback", None)
        finished.append(item)
    if any(item.get(BUILDER_KEY) for item in finished):
        # Stable: items appended the old way keep their place among themselves.
        finished.sort(key=lambda item: (item.get("order", DEFAULT_ITEM_ORDER), _link_text(item)))
    return finished


def order_groups(groups: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Groups by their order, ties by key; unchanged when no group came from the builder."""
    groups = list(groups)
    if not any(group.get(BUILDER_KEY) for group in groups):
        return groups
    return sorted(
        groups,
        key=lambda group: (
            group.get("order", UNORDERED_GROUP if not group.get(BUILDER_KEY) else DEFAULT_GROUP_ORDER),
            # Unordered (appended) groups have no key and keep their relative order (stable sort).
            str(group.get("key", "")) if group.get(BUILDER_KEY) else "",
        ),
    )
