"""The admin's sidebar: Radio Creștin's pages grouped by what staff do, in admin_portal's sidebar builder.

Lists shown as one section with tabs (an admin's ``ui_section``) get one sidebar entry that points at the section's
first list and stays current on all of them. The shared apps' own groups (users, backups, Celery) are folded into
Administration by ``fold_shared_groups``, which the project's settings call after every app has added its entries.
"""

from __future__ import annotations

from typing import Any

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.sidebar import BUILDER_KEY, add_sidebar_item, register_sidebar_group

GROUPS = (
    ("stations", _("Stations"), 10),
    ("music", _("Music"), 20),
    ("listeners", _("Listeners"), 30),
    ("content", _("Content"), 40),
    ("partners", _("Partners"), 50),
)
ADMINISTRATION = "administration"

# (group, title, icon, the lists it opens (the first is its link), g-key shortcut or "", count callable path or "").
# A list is a radio_crestin model name, or "<app label>.<model name>" for another app's.
PAGES = (
    ("stations", _("Stations"), "wave", ("stations",), "s", ""),
    ("stations", _("Live"), "activity", ("stationsnowplaying", "stationsuptime", "stationsnowplayinghistory"), "l", ""),
    ("stations", _("Station setup"), "wrench",
     ("stationstreams", "stationsmetadatafetch", "stationplaylistitems", "stationtostationgroup"), "", ""),
    ("stations", _("Station groups"), "folder", ("stationgroups",), "", ""),
    ("music", _("Songs"), "disc", ("songs",), "m", ""),
    ("music", _("Artists"), "user", ("artists",), "", ""),
    ("music", _("Thumbnail checks"), "eye", ("songthumbnailchecks",), "", ""),
    ("listeners", _("App users"), "users", ("appusers",), "u", ""),
    ("listeners", _("Listening sessions"), "pulse", ("listeningsessions",), "", ""),
    ("listeners", _("Reviews"), "star", ("reviews",), "", ""),
    ("listeners", _("Share links"), "link", ("sharelink", "sharelinkvisit"), "", ""),
    ("content", _("Announcements"), "send", ("announcement", "announcementcategory"), "a", ""),
    ("content", _("Posts"), "file", ("posts",), "", ""),
    ("content", _("Daily verses"), "book", ("dailyverse",), "", ""),
    ("content", _("Background images"), "layers", ("backgroundimage",), "", ""),
    ("content", _("Forms"), "listchecks", ("form", "formsubmission"), "", ""),
    ("partners", _("Contact messages"), "inbox", ("contactmessage",), "i",
     "superapp.apps.radio_crestin.sidebar.open_contact_messages"),
    ("partners", _("Station owners"), "building", ("stationowner", "agreement"), "o", ""),
    ("partners", _("Terms"), "policy", ("partners.termsversion", "partners.termsdecision"), "", ""),
)

# Configuration pages staff open rarely: under Administration › Configuration.
CONFIGURATION = (
    (_("Station platforms"), ("stationplatformsettings",)),
    (_("Metadata categories"), ("stationmetadatafetchcategories",)),
    (_("Announcement settings"), ("announcementsettings",)),
    (_("Session recording"), ("sessionrecordingconfig", "sessionrecordingoverride")),
)


def app_and_model(name: str) -> tuple[str, str]:
    """("radio_crestin", "stations") for "stations", ("partners", "termsversion") for "partners.termsversion"."""
    app, _dot, model = name.rpartition(".")
    return app or "radio_crestin", model


def _changelist(model_name: str) -> Any:
    app, model = app_and_model(model_name)
    return reverse_lazy(f"admin:{app}_{model}_changelist")


def _on_any(model_names: tuple[str, ...]):
    """The sidebar's ``active``: current on every page of these lists (their records too)."""
    prefixes = tuple("/{}/{}/".format(*app_and_model(name)) for name in model_names)

    def active(request) -> bool:
        return any(prefix in request.path for prefix in prefixes)

    return active


def _item(title: Any, icon: str, model_names: tuple[str, ...], shortcut: str = "", count: str = "") -> dict:
    item = {
        "title": title,
        "icon": icon,
        "link": _changelist(model_names[0]),
        "permission": "{}.view_{}".format(*app_and_model(model_names[0])),
    }
    if len(model_names) > 1:
        item["active"] = _on_any(model_names)
    if shortcut:
        item["shortcut"] = shortcut
    if count:
        item["count"] = count
    return item


def add_pages(main_settings: dict) -> None:
    register_sidebar_group(main_settings, "home", "", order=0)  # no heading: the overview opens the sidebar
    add_sidebar_item(main_settings, "home", {
        "title": _("Overview"), "icon": "home", "link": reverse_lazy("admin:index"), "shortcut": "h",
    })
    for key, title, order in GROUPS:
        register_sidebar_group(main_settings, key, title, order=order)
    for order, (group, title, icon, model_names, shortcut, count) in enumerate(PAGES):
        add_sidebar_item(main_settings, group, _item(title, icon, model_names, shortcut, count), order=order * 10)
    add_sidebar_item(main_settings, ADMINISTRATION, {
        "title": _("Configuration"),
        "icon": "sliders",
        "items": [_item(title, "", model_names) for title, model_names in CONFIGURATION],
    }, order=60)


def _url_names(group: dict) -> set[str]:
    """The URL names its items' lazy links (reverse_lazy) will resolve, read without resolving them."""
    names = set()
    for item in group.get("items", []):
        args = getattr(item.get("link"), "_args", ())
        if args and isinstance(args[0], str):
            names.add(args[0])
    return names


def fold_shared_groups(main_settings: dict) -> None:
    """Moves the groups the shared apps append on their own (users, backups, Celery) and our Accounts pages under
    Administration, each as one entry with its pages under it, so the sidebar starts with Radio Creștin's work. The
    account pages (invitations, email addresses, second factors) join Users."""
    navigation = main_settings["UNFOLD"]["SIDEBAR"]["navigation"]
    folded = [group for group in navigation if not group.get(BUILDER_KEY) or group.get("key") == "accounts"]
    # By identity: comparing the dicts would read their lazy titles before the apps load.
    navigation[:] = [group for group in navigation if not any(group is moved for moved in folded)]
    accounts = next((group for group in folded if group.get("key") == "accounts"), None)
    users = next((group for group in folded if any(
        name.startswith(("admin:authentication_", "admin:auth_group")) for name in _url_names(group))), None)
    for order, group in enumerate(folded):
        if group is accounts and users is not None:
            continue
        items = list(group.get("items", []))
        if group is users and accounts is not None:
            items += accounts.get("items", [])
        is_celery = any(name.startswith("admin:django_celery") for name in _url_names(group))
        add_sidebar_item(main_settings, ADMINISTRATION, {
            # Titles are lazy: never read them before the apps load.
            "title": _("Background tasks") if is_celery else group["title"] if "title" in group else _("More"),
            "icon": (group.get("items") or [{}])[0].get("icon", "apps"),
            # In the order listed here: the builder sorts sub-items by their own order.
            "items": [
                {**{key: value for key, value in item.items() if key != "icon"}, "order": position * 10}
                for position, item in enumerate(items)
            ],
        }, order=10 + order)


def open_contact_messages(request) -> int:
    """Contact messages still to handle, the inbox's default view: counted at most every 30 s, as every admin page
    draws the sidebar."""
    from django.core.cache import cache  # noqa: PLC0415

    from .models.contact_messages import CLOSED_STATUSES, ContactMessage  # noqa: PLC0415

    return cache.get_or_set(
        "radio_crestin:sidebar:open_contact_messages",
        lambda: ContactMessage.objects.exclude(status__in=CLOSED_STATUSES).count(),
        30,
    )
