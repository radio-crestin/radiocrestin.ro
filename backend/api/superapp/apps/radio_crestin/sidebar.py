"""The admin's sidebar: Radio Creștin's pages grouped by what staff do, in admin_portal's sidebar builder, and the
partners' own (station owners and music producers sign in to the same admin, partners/access.py).

Lists shown as one section with tabs (an admin's ``ui_section``) get one sidebar entry that points at the section's
first list and stays current on all of them. The shared apps' own groups (users, backups, Celery) are folded into
Administration by ``fold_shared_groups``, which the project's settings call after every app has added its entries.

The role switch: staff's pages (PAGES, CONFIGURATION, Overview) never show to a partner and the partners' pages
(PARTNER_PAGES) only to partners, whatever their permissions; the shared apps' pages need permissions partners
don't hold.
"""

from __future__ import annotations

from typing import Any

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.sidebar import BUILDER_KEY, add_sidebar_item, allowed, register_sidebar_group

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

# The partners' pages: (group, title, icon, link, who, g-key shortcut or ""). The link is a list ("partners.<model>"
# of a PartnerModelAdmin, its view permission needed) or a page's URL name ("admin:..."); who: "all", "station"
# (station owners) or "producer" (music producers).
PARTNER_GROUPS = (
    ("partner", "", 1),
    ("partner_account", _("Account"), 2),
)
PARTNER_PAGES = (
    ("partner", _("Reviews"), "star", "partners.partnerreview", "station", "r"),
    ("partner", _("Songs"), "disc", "partners.partnersong", "station", "m"),
    ("partner", _("My stations"), "wave", "partners.partnerstation", "station", "s"),
    ("partner", _("My details"), "user", "admin:partners_producer", "producer", "d"),
    ("partner_account", _("Public contacts"), "contacts", "admin:partners_contacts", "station", ""),
    ("partner_account", _("Terms"), "policy", "admin:partners_terms", "all", ""),
    ("partner_account", _("My account"), "usercircle", "admin:partners_account", "all", ""),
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


def _is_partner(request) -> bool:
    from superapp.apps.partners.access import is_partner_request  # noqa: PLC0415

    return is_partner_request(request)


def for_staff(*permissions: str):
    """A sidebar ``permission``: staff holding these permissions, never a partner."""
    holds = allowed(*permissions)

    def check(request) -> bool:
        return not _is_partner(request) and holds(request)

    return check


def for_partners(who: str = "all", *permissions: str):
    """A sidebar ``permission``: a partner of this kind ("all", "station", "producer"), holding these permissions."""
    holds = allowed(*permissions)

    def check(request) -> bool:
        from superapp.apps.partners import access  # noqa: PLC0415

        kinds = {"all": access.is_partner_request, "station": access.is_station_owner, "producer": access.is_producer}
        return kinds[who](request) and holds(request)

    return check


def _item(title: Any, icon: str, model_names: tuple[str, ...], shortcut: str = "", count: str = "") -> dict:
    item = {
        "title": title,
        "icon": icon,
        "link": _changelist(model_names[0]),
        "permission": for_staff("{}.view_{}".format(*app_and_model(model_names[0]))),
    }
    if len(model_names) > 1:
        item["active"] = _on_any(model_names)
    if shortcut:
        item["shortcut"] = shortcut
    if count:
        item["count"] = count
    return item


def _partner_item(title: Any, icon: str, link: str, who: str, shortcut: str = "") -> dict:
    if link.startswith("admin:"):
        item = {"title": title, "icon": icon, "link": reverse_lazy(link), "permission": for_partners(who)}
    else:
        item = {
            "title": title,
            "icon": icon,
            "link": _changelist(link),
            "permission": for_partners(who, "{}.view_{}".format(*app_and_model(link))),
        }
    if shortcut:
        item["shortcut"] = shortcut
    return item


def add_partner_pages(main_settings: dict) -> None:
    add_sidebar_item(main_settings, "home", {
        "title": _("Home"), "icon": "home", "link": reverse_lazy("admin:index"), "shortcut": "h",
        "permission": for_partners(),
    })
    for key, title, order in PARTNER_GROUPS:
        register_sidebar_group(main_settings, key, title, order=order)
    for order, (group, title, icon, link, who, shortcut) in enumerate(PARTNER_PAGES):
        add_sidebar_item(main_settings, group, _partner_item(title, icon, link, who, shortcut), order=order * 10)


def add_pages(main_settings: dict) -> None:
    register_sidebar_group(main_settings, "home", "", order=0)  # no heading: the overview opens the sidebar
    add_sidebar_item(main_settings, "home", {
        "title": _("Overview"), "icon": "home", "link": reverse_lazy("admin:index"), "shortcut": "h",
        "permission": for_staff(),
    })
    for key, title, order in GROUPS:
        register_sidebar_group(main_settings, key, title, order=order)
    for order, (group, title, icon, model_names, shortcut, count) in enumerate(PAGES):
        add_sidebar_item(main_settings, group, _item(title, icon, model_names, shortcut, count), order=order * 10)
    add_sidebar_item(main_settings, ADMINISTRATION, {
        "title": _("Configuration"),
        "icon": "sliders",
        "items": [_item(title, "", model_names) for title, model_names in CONFIGURATION],
        "permission": for_staff(),
    }, order=60)
    add_partner_pages(main_settings)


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
