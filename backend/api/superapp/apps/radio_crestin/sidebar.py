"""The admin's sidebar, in admin_portal's sidebar builder: staff's pages in the order of their day, and the partners'
own (station owners and music producers sign in to the same admin, partners/access.py).

Staff (STAFF): what needs them every day first, with a count of what waits (open messages, stations needing
attention, partners' changes to review); then the content they look after every week; what they open rarely is
under Administration, each area one entry whose pages open under it. A page that is a section of lists (an admin's
``ui_section``, shown as tabs) is one entry pointing at its first list, current on all of them. The shared apps' own
groups (users, backups, Celery) and pages (health, audit trail, API documentation) are folded into Administration by
``fold_shared_groups``, which the project's settings call after every app has added its entries. The admin's
Settings has the top bar's gear (and ``g ,``), not a sidebar entry (SUPERAPP_SETTINGS_SIDEBAR_GROUP).

Partners (PARTNER_PAGES): their home, their stations, what was played and what listeners say, their account.

The role switch: staff's pages never show to a partner and the partners' pages only to partners, whatever their
permissions; the shared apps' pages need permissions partners don't hold.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from superapp.apps.admin_portal.sidebar import BUILDER_KEY, add_sidebar_item, allowed, register_sidebar_group


@dataclass(frozen=True)
class Page:
    """A sidebar entry: the lists it opens (a radio_crestin model name, or "<app label>.<model name>"; the first is
    its link, all keep it current: a section's tabs), its "g" key, the count of what waits there (a function of this
    module, called with the request) and the pages that open under it. Without lists it only opens its pages."""

    title: Any
    lists: tuple[str, ...] = ()
    icon: str = ""
    key: str = ""
    count: str = ""
    pages: tuple[Page, ...] = ()


DAILY, CONTENT, ADMINISTRATION = "home", "content", "administration"
STAFF_GROUPS = (
    (DAILY, "", 0),  # no heading: the day's work opens the sidebar
    (CONTENT, _("Content"), 20),
    # Administration is the shared apps' group (order 900): what staff open rarely.
)
STAFF = (
    (DAILY, (
        # Messages is the site's contact form (its count: the messages still to handle); the email inbox (the email
        # app's) opens under it as "Email", with its own count, the conversations with unread mail: contact messages
        # are mailed to it too. Not "Inbox": next to "Messages" it read as the same mail, counted twice.
        Page(_("Messages"), ("contactmessage",), "inbox", "i", "open_contact_messages", pages=(
            Page(pgettext_lazy("sidebar", "Email"), ("email.thread",), count="unread_emails"),
            Page(_("Email contacts"), ("email.contact",)),
        )),
        # A station's own records (uptime, history, streams, scrapers, playlist items, groups) are in the Stations list
        # and on its page; their lists redirect there (station_display.ListOnStationPage). The groups are the section's
        # second tab (STATIONS_SECTION), as Announcements' categories.
        Page(_("Stations"), ("stations", "stationgroups"), "wave", "s", "stations_needing_attention"),
        Page(_("Partners"), ("agreement", "stationowner"), "building", "p", "changes_to_review", pages=(
            # Station owners' articles and announcements, live only once approved (partners services/content_changes).
            Page(pgettext_lazy("sidebar", "Content to approve"), ("partners.contentchange",),
                 count="content_to_approve"),
            Page(_("Terms"), ("partners.termsversion", "partners.termsdecision")),
        )),
        Page(_("Reviews"), ("reviews",), "star", "r"),
    )),
    (CONTENT, (
        Page(_("Announcements"), ("announcement", "announcementcategory"), "send", "a", pages=(
            Page(_("Forms"), ("form", "formsubmission")),
        )),
        Page(_("Music"), ("songs", "artists", "songthumbnailchecks", "songvariant"), "disc", "m", pages=(
            # Its own section's tabs: reports, songs without lyrics, recordings, terms (songs.py LYRICS_SECTION).
            Page(_("Lyrics"), ("lyricsreport", "songwithoutlyrics", "songrecording", "songterm"),
                 count="open_lyrics_reports"),
            Page(_("YouTube channels"), ("youtubechannel",)),
            # The songs' and the background pictures' categories.
            Page(_("Categories"), ("contentcategory",)),
        )),
        # Stories (the apps' stories row and the website's /story/ pages): their comments and the profiles that write them.
        Page(_("Stories"), ("story",), "play", pages=(
            Page(_("Story comments"), ("storycomment",)),
            Page(_("Profiles"), ("profile",)),
        )),
        Page(_("Daily verses"), ("dailyverse",), "book", "v"),
        Page(_("Posts"), ("posts",), "file"),
        Page(_("Background images"), ("backgroundimage", "backgroundvideo"), "layers"),
    )),
    (ADMINISTRATION, (
        Page(_("Listeners"), icon="users", pages=(
            Page(_("App users"), ("appusers",), key="u"),
            Page(_("Listening sessions"), ("listeningsessions",)),
            Page(_("Share links"), ("sharelink", "sharelinkvisit")),
        )),
        Page(_("Configuration"), icon="sliders", pages=(
            Page(_("Station platforms"), ("stationplatformsettings",)),
            Page(_("Mailboxes"), ("email.mailbox",)),
            Page(_("Announcement settings"), ("announcementsettings",)),
            Page(_("Story settings"), ("storysettings",)),
            # Sidebar wording where the Romanian would not fit the sidebar's width ("Înregistrare sesiuni").
            Page(pgettext_lazy("sidebar", "Session recording"), ("sessionrecordingconfig", "sessionrecordingoverride")),
        )),
        # Then Users and System (fold_shared_groups).
    )),
)
# The shared apps' pages Administration › System gathers, in this order, wherever the apps put them (URL names).
SYSTEM = (
    "admin:platform_health",
    "admin:django_celery_beat_periodictask_changelist",
    "admin:django_celery_results_taskresult_changelist",
    "admin:django_celery_results_groupresult_changelist",
    "admin:backups_backup_changelist",
    "admin:backups_restore_changelist",
    "admin:admin_portal_auditevent_changelist",
    # How people sign in: set up once, by superusers.
    "admin:authentication_directoryconnection_changelist",
    "admin:socialaccount_socialapp_changelist",
    "admin:api_docs",
)

# Shorter titles for the shared apps' pages whose Romanian would not fit the sidebar's width, by URL name.
SHORT_TITLES = {
    "admin:authentication_directoryconnection_changelist": pgettext_lazy("sidebar", "Directory sign-in"),
    "admin:socialaccount_socialapp_changelist": pgettext_lazy("sidebar", "External sign-in"),
}

# The shared apps' pages that stand for more lists than their own (their section's tabs and the lists a record opens),
# by URL name: current on those lists too.
ALSO_CURRENT_ON = {
    "admin:authentication_user_changelist": (
        "authentication.user", "authentication.invite", "account.emailaddress", "mfa.authenticator",
    ),
    "admin:socialaccount_socialapp_changelist": (
        "socialaccount.socialapp", "socialaccount.socialaccount", "socialaccount.socialtoken",
    ),
}

# The partners' pages: (group, title, icon, link, who, g key or ""). The link is a list ("partners.<model>" of a
# PartnerModelAdmin, its view permission needed) or a page's URL name ("admin:..."); who: "all", "station" (station
# owners) or "producer" (music producers). Home (their dashboard) opens the sidebar without a heading (add_partner_pages),
# a producer's details beside it; a station owner's daily work is grouped under "Stations" (its stations, what they
# played, what listeners say, what they publish: articles and announcements), and My account, which holds the rest (public contacts, terms, password), under
# "Settings" (the user: "group the sidebar things, add one for stations").
PARTNER_GROUPS = (
    ("partner", "", 1),
    ("partner_stations", _("Stations"), 2),
    ("partner_settings", _("Settings"), 3),
)
PARTNER_PAGES = (
    ("partner", _("My details"), "user", "admin:partners_producer", "producer", "d"),
    ("partner_stations", _("My stations"), "wave", "partners.partnerstation", "station", "s"),
    ("partner_stations", _("Songs"), "disc", "partners.partnersong", "station", "m"),
    ("partner_stations", _("Reviews"), "star", "partners.partnerreview", "station", "r"),
    ("partner_stations", _("Articles"), "file", "partners.partnerpost", "station", ""),
    ("partner_stations", _("Announcements"), "send", "partners.partnerannouncement", "station", ""),
    ("partner_settings", _("My account"), "usercircle", "admin:partners_account", "all", "a"),
)
# What waits on a partner page, by its link: the import path of a callable(request) -> int, kept cached by the app
# that owns it (every admin page the partner opens draws the sidebar). Its number shows as the entry's badge.
PARTNER_COUNTS = {
    # Its stations still waiting for its review (the stations guide's), and the reviews it hasn't opened yet.
    "partners.partnerstation": "superapp.apps.partners.badges.stations_to_review",
    "partners.partnerreview": "superapp.apps.partners.badges.unopened_reviews",
}


def app_and_model(name: str) -> tuple[str, str]:
    """("radio_crestin", "stations") for "stations", ("partners", "termsversion") for "partners.termsversion"."""
    app, _dot, model = name.rpartition(".")
    return app or "radio_crestin", model


def _changelist(model_name: str) -> Any:
    app, model = app_and_model(model_name)
    return reverse_lazy(f"admin:{app}_{model}_changelist")


def _view_permission(model_name: str) -> str:
    return "{}.view_{}".format(*app_and_model(model_name))


def _on_any(model_names: tuple[str, ...]) -> Callable:
    """The sidebar's ``active``: current on every page of these lists (their records too)."""
    prefixes = tuple("/{}/{}/".format(*app_and_model(name)) for name in model_names)

    def active(request) -> bool:
        return any(prefix in request.path for prefix in prefixes)

    return active


def _is_partner(request) -> bool:
    from superapp.apps.partners.access import is_partner_request  # noqa: PLC0415

    return is_partner_request(request)


def for_staff(*permissions: str) -> Callable:
    """A sidebar ``permission``: staff holding these permissions, never a partner."""
    holds = allowed(*permissions)

    def check(request) -> bool:
        return not _is_partner(request) and holds(request)

    return check


def for_partners(who: str = "all", *permissions: str) -> Callable:
    """A sidebar ``permission``: a partner of this kind ("all", "station", "producer"), holding these permissions."""
    holds = allowed(*permissions)

    def check(request) -> bool:
        from superapp.apps.partners import access  # noqa: PLC0415

        kinds = {"all": access.is_partner_request, "station": access.is_station_owner, "producer": access.is_producer}
        return kinds[who](request) and holds(request)

    return check


def _count(name: str) -> str:
    return f"{__name__}.{name}"


def _staff_item(page: Page) -> dict:
    item: dict[str, Any] = {"title": page.title, "icon": page.icon}
    if page.lists:
        item["link"] = _changelist(page.lists[0])
        item["permission"] = for_staff(_view_permission(page.lists[0]))
        if len(page.lists) > 1:
            item["active"] = _on_any(page.lists)
    else:
        item["permission"] = for_staff()  # shown while one of its pages is (admin_portal's finish_items)
    if page.key:
        item["shortcut"] = page.key
    if page.count:
        item["count"] = _count(page.count)
    if page.pages:
        # In the order listed: the builder sorts sub-items by their own order.
        item["items"] = [{**_staff_item(sub), "order": position * 10} for position, sub in enumerate(page.pages)]
    return item


def _partner_item(title: Any, icon: str, link: str, who: str, shortcut: str = "") -> dict:
    if link.startswith("admin:"):
        item = {"title": title, "icon": icon, "link": reverse_lazy(link), "permission": for_partners(who)}
    else:
        item = {
            "title": title,
            "icon": icon,
            "link": _changelist(link),
            "permission": for_partners(who, _view_permission(link)),
        }
    if shortcut:
        item["shortcut"] = shortcut
    if link in PARTNER_COUNTS:
        item["count"] = PARTNER_COUNTS[link]
    return item


def add_partner_pages(main_settings: dict) -> None:
    for key, title, order in PARTNER_GROUPS:
        register_sidebar_group(main_settings, key, title, order=order)
    add_sidebar_item(main_settings, PARTNER_GROUPS[0][0], {
        "title": _("Home"), "icon": "home", "link": reverse_lazy("admin:index"), "shortcut": "h",
        "permission": for_partners(),
    }, order=0)
    for position, (group, title, icon, link, who, shortcut) in enumerate(PARTNER_PAGES, start=1):
        add_sidebar_item(main_settings, group, _partner_item(title, icon, link, who, shortcut), order=position * 10)


def add_pages(main_settings: dict) -> None:
    for key, title, order in STAFF_GROUPS:
        register_sidebar_group(main_settings, key, title, order=order)
    add_sidebar_item(main_settings, DAILY, {
        "title": _("Overview"), "icon": "home", "link": reverse_lazy("admin:index"), "shortcut": "h",
        "permission": for_staff(),
    }, order=0)
    for group, pages in STAFF:
        for position, page in enumerate(pages, start=1):
            add_sidebar_item(main_settings, group, _staff_item(page), order=position * 10)
    add_partner_pages(main_settings)


# ---------------------------------------------------------------------------------------------------------------------
# Administration: the shared apps' groups and pages folded under it


def _url_name(item: dict) -> str:
    """The URL name a lazy link (reverse_lazy) will resolve, read without resolving it."""
    args = getattr(item.get("link"), "_args", ())
    return args[0] if args and isinstance(args[0], str) else ""


def _sub_items(items: list[dict]) -> list[dict]:
    """Pages under an entry, in the order given (the builder sorts sub-items by their own order), without icons, with
    SHORT_TITLES, current on ALSO_CURRENT_ON's lists."""
    return [
        {
            **{key: value for key, value in item.items() if key != "icon"},
            "title": SHORT_TITLES.get(_url_name(item), item.get("title")),
            "order": position * 10,
            **({"active": _on_any(ALSO_CURRENT_ON[_url_name(item)])} if _url_name(item) in ALSO_CURRENT_ON else {}),
        }
        for position, item in enumerate(items)
    ]


def _placed_by_staff() -> set[str]:
    """The URL names of the lists STAFF's entries and pages link to."""
    found = set()

    def walk(pages: tuple[Page, ...]) -> None:
        for page in pages:
            if page.lists:
                found.add("admin:{}_{}_changelist".format(*app_and_model(page.lists[0])))
            walk(page.pages)

    for _group, pages in STAFF:
        walk(pages)
    return found


def _take_system_pages(groups: list[dict]) -> list[dict]:
    """Removes SYSTEM's pages from these groups' items; returns them in SYSTEM's order."""
    found = {}
    for group in groups:
        kept = []
        for item in group.get("items", []):
            if _url_name(item) in SYSTEM:
                found[_url_name(item)] = item
            else:
                kept.append(item)
        group["items"] = kept
    return [found[name] for name in SYSTEM if name in found]


def fold_shared_groups(main_settings: dict) -> None:
    """Moves the groups the shared apps append on their own (users, backups, Celery) and our Accounts pages under
    Administration, so the sidebar starts with Radio Creștin's work: Users (people and their groups; a person's sign-in
    records open from their page), then System (SYSTEM: health, background tasks, backups, audit trail, sign-in
    providers, API documentation, taken out of Administration's own entries too). Another app's group gets an entry
    of its own."""
    navigation = main_settings["UNFOLD"]["SIDEBAR"]["navigation"]
    folded = [group for group in navigation if not group.get(BUILDER_KEY) or group.get("key") == "accounts"]
    placed = _placed_by_staff()
    for group in folded:  # a shared app's page STAFF puts elsewhere (the email app's, under Messages) shows there only
        group["items"] = [item for item in group.get("items", []) if _url_name(item) not in placed]
    # By identity: comparing the dicts would read their lazy titles before the apps load.
    navigation[:] = [group for group in navigation if not any(group is moved for moved in folded)]
    administration = [group for group in navigation if group.get(BUILDER_KEY) and group.get("key") == ADMINISTRATION]
    system = _take_system_pages(folded + administration)

    accounts = next((group for group in folded if group.get("key") == "accounts"), None)
    users = next((group for group in folded if any(
        _url_name(item).startswith(("admin:authentication_", "admin:auth_group")) for item in group.get("items", [])
    )), None)
    after = len(STAFF[-1][1]) + 1
    for order, group in enumerate(folded, start=after):
        if (group is accounts and users is not None) or not group.get("items"):
            continue  # joined Users, or all its pages went to System
        items = list(group["items"])
        if group is users and accounts is not None:
            items += accounts.get("items", [])
        add_sidebar_item(main_settings, ADMINISTRATION, {
            # Titles are lazy: never read them before the apps load.
            "title": group["title"] if "title" in group else _("More"),
            "icon": (group.get("items") or [{}])[0].get("icon", "apps"),
            "items": _sub_items(items),
        }, order=order * 10)
    if system:
        add_sidebar_item(main_settings, ADMINISTRATION, {
            # Its own context: the theme's "System" is a choice of appearance ("like the system").
            "title": pgettext_lazy("sidebar", "System"), "icon": "server", "items": _sub_items(system),
        }, order=(after + len(folded)) * 10)


def drop_user_type_tabs(main_settings: dict) -> None:
    """Users has its section's tabs (Users, Invitations) and the views Staff, Partners and Invited (admin/people.py):
    the authentication app's "Authenticated users / Anonymous users" tabs would be a third row. That choice stays in
    the list's filters ("User type")."""
    tabs = main_settings.get("UNFOLD", {}).get("TABS", [])
    tabs[:] = [tab for tab in tabs if "authentication.user" not in tab.get("models", ())]


# ---------------------------------------------------------------------------------------------------------------------
# Counts: what waits on a page. Every admin page draws the sidebar, so each is one indexed count, kept a short while
# and left behind at once when what it counts is saved (the overview's cache versions, services/overview_cache.py).


def _kept(name: str, topic: str, count: Callable[[], int], seconds: int) -> int:
    from django.core.cache import cache  # noqa: PLC0415

    from .services import overview_cache  # noqa: PLC0415

    return cache.get_or_set(f"radio_crestin:sidebar:{name}:{overview_cache.version(topic)}", count, seconds)


def open_contact_messages(request) -> int:
    """Contact messages still to handle: the inbox's default view."""
    from .models.contact_messages import CLOSED_STATUSES, ContactMessage  # noqa: PLC0415
    from .services.overview_cache import INBOX  # noqa: PLC0415

    return _kept("open_contact_messages", INBOX,
                 lambda: ContactMessage.objects.exclude(status__in=CLOSED_STATUSES).count(), 30)


def stations_needing_attention(request) -> int:
    """Enabled stations that are down, not reporting, or whose titles stopped lately (station_health.badge_q); a
    station that sends no titles at all is only in the list's "Needs attention" tab, with its reason."""
    from .models import Stations  # noqa: PLC0415
    from .services import station_health  # noqa: PLC0415
    from .services.overview_cache import STATIONS  # noqa: PLC0415

    # Uptime and songs move without a save: kept a minute, as the Overview's.
    return _kept("stations_needing_attention", STATIONS,
                 lambda: Stations.objects.filter(station_health.badge_q()).count(), 60)


def open_lyrics_reports(request) -> int:
    """Listeners' reports of wrong lyrics still to check (kept a while: models/lyrics_reports.py)."""
    from .models.lyrics_reports import open_reports_count  # noqa: PLC0415

    return open_reports_count()


# Forgotten as soon as a conversation is saved or deleted (archived, read, synced: signals/unread_emails.py), so the
# badge follows the inbox at once; the 30 s only bound a change that skips the model.
UNREAD_EMAILS_KEY = "radio_crestin:sidebar:unread_emails"


def unread_emails(request) -> int:
    """Conversations in the email inbox with unread mail."""
    from django.core.cache import cache  # noqa: PLC0415

    from superapp.apps.email.services import folders  # noqa: PLC0415

    return cache.get_or_set(UNREAD_EMAILS_KEY, folders.unread_count, 30)


def content_to_approve(request) -> int:
    """Station owners' articles and announcements waiting for staff's approval."""
    from django.core.cache import cache  # noqa: PLC0415

    from superapp.apps.partners.services import content_changes  # noqa: PLC0415

    return cache.get_or_set(content_changes.WAITING_COUNT_KEY, content_changes.waiting_count, 60)


def changes_to_review(request) -> int:
    """Partners' answers whose changes to public details wait for staff's "Review changes"."""
    from .models import Agreement  # noqa: PLC0415
    from .services.overview_cache import AGREEMENTS  # noqa: PLC0415

    return _kept("changes_to_review", AGREEMENTS, lambda: Agreement.objects.filter(to_review=True).count(), 60)
