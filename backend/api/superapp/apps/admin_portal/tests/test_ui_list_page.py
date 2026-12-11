"""The theme's list page (themes/dashboard/DESIGN_SYSTEM.md §10, ui/admin.py, ui/table.py): count cards (ui_view_counts)
counted in one query and cached safely, filters and pills read from the URL, the empty and "No results" states, the
pagination, the table's column kinds and dates, and a query count that doesn't grow with the rows. Saved views as
tabs, the Filter popover's filters and Table settings: test_ui_list_views.py."""

import datetime as dt
from unittest import mock

from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.db import connection
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone, translation

from ..ui import admin as ui_admin
from ..ui import record, table
from ..ui.pages import DetailRow
from .urls_list import hidden_rail_site, rail_site, tenant_site

URLS = "superapp.apps.admin_portal.tests.urls_list"


def _user(name, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    return user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})


@override_settings(ROOT_URLCONF=URLS)
class CountCardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = _user("cards", is_staff=True, is_superuser=True)
        for name in ("Editor A", "Editor B", "Reader A", "Other"):
            Group.objects.create(name=name)

    def _changelist(self, tenant="", query=""):
        request = RequestFactory().get("/", {"q": query} if query else {})
        request.user = self.user
        request.tenant = tenant
        return tenant_site._registry[Group].get_changelist_instance(request)

    def test_every_count_in_one_query(self):
        cl = self._changelist()
        with CaptureQueriesContext(connection) as queries:
            cards = cl.ui_views()
        self.assertEqual(len(queries), 2, [q["sql"][:120] for q in queries])  # the person's saved views, every count
        self.assertEqual([(card["label"], card["count"]) for card in cards], [("All", 4), ("Editors", 2), ("Readers", 1)])

    def test_the_counts_follow_the_search(self):
        cards = self._changelist(query="Editor").ui_views()
        self.assertEqual([card["count"] for card in cards], [2, 2, 0])

    def test_cached_counts_never_cross_scopes(self):
        # The same person in two organisations: get_queryset scopes the rows per request, so the key must too.
        with mock.patch.object(ui_admin, "SLOW_COUNT_SECONDS", 0):
            editors = self._changelist(tenant="Editor").ui_views()
            readers = self._changelist(tenant="Reader").ui_views()
            again = self._changelist(tenant="Editor")
            with CaptureQueriesContext(connection) as queries:
                cached = again.ui_views()
        self.assertEqual(editors[0]["count"], 2)
        self.assertEqual(readers[0]["count"], 1)
        self.assertEqual(cached[0]["count"], 2)
        self.assertEqual(len(queries), 1)  # the person's saved views; the counts from the cache, under their scope's key

    def test_fast_counts_are_not_cached(self):
        self._changelist().ui_views()
        Group.objects.create(name="Editor C")
        self.assertEqual(self._changelist().ui_views()[1]["count"], 3)


@override_settings(ROOT_URLCONF=URLS)
class RailTests(TestCase):
    """The summary rail names only what the page shows this person and records they may view (ui/record.py)."""

    def setUp(self):
        self.owner = _user("owner")
        self.entry = LogEntry.objects.create(
            user=self.owner, content_type=ContentType.objects.get_for_model(Group), object_id="1",
            object_repr="Editors", action_flag=ADDITION, change_message="",
        )  # fmt: skip

    def _rows(self, site, user):
        request = RequestFactory().get("/")
        request.user = user
        return {str(row.label): row for row in record.rail_rows(site._registry[LogEntry], request, self.entry)}

    def test_a_related_record_the_person_may_view_is_linked(self):
        rows = self._rows(rail_site, _user("boss", is_staff=True, is_superuser=True))
        self.assertEqual(rows["User"].value, str(self.owner))
        self.assertEqual(rows["User"].href, reverse("rail_test:auth_user_change", args=[self.owner.pk]))

    def test_a_related_record_the_person_may_not_view_has_no_row(self):
        reader = _user("reader", is_staff=True)
        reader.user_permissions.add(Permission.objects.get(codename="view_logentry"))
        rows = self._rows(rail_site, get_user_model().objects.get(pk=reader.pk))
        self.assertNotIn("User", rows)
        self.assertNotIn(str(self.owner), [str(row.value) for row in rows.values()])

    def test_a_field_the_page_leaves_out_never_appears(self):
        rows = self._rows(hidden_rail_site, _user("chief", is_staff=True, is_superuser=True))
        self.assertNotIn("User", rows)
        self.assertNotIn(str(self.owner), [str(row.value) for row in rows.values()])
        self.assertIn("ID", rows)


@override_settings(ROOT_URLCONF=URLS)
class ListPageTests(TestCase):
    """The list page as a person sees it: chips from the URL, empty states, pagination, the table and its menu."""

    def setUp(self):
        cache.clear()
        self.client.force_login(_user("lister", is_staff=True, is_superuser=True))
        self.url = reverse("list_test:auth_group_changelist")

    def _get(self, query=""):
        response = self.client.get(f"{self.url}{query}")
        self.assertEqual(response.status_code, 200)
        return response

    def _groups(self, count, prefix="Editor"):
        Group.objects.bulk_create(Group(name=f"{prefix} {index:03d}") for index in range(count))

    def test_filters_and_pills_read_their_state_from_the_url(self):
        self._groups(2)
        idle = self._get().context["cl"]
        self.assertEqual([(item.title, item.kind, item.active) for item in idle.ui_filters()], [("Name", "text", False)])
        self.assertEqual(idle.ui_pills(), [])
        response = self._get("?name__icontains=Editor+001&p=2")
        cl = response.context["cl"]
        pill = cl.ui_pills()[0]
        self.assertEqual((pill.title, pill.value), ("Name", "contains “Editor 001”"))
        self.assertNotIn("name__icontains", pill.remove)  # ⊗ drops the filter (and the page)
        self.assertNotIn("p=", pill.remove)
        self.assertEqual(cl.result_count, 1)
        self.assertContains(response, "1 filter")
        self.assertContains(response, "Clear filters")
        self.assertNotContains(self._get(), "Clear filters")

    def test_an_empty_list_offers_the_add_action(self):
        response = self._get()
        empty = response.content.decode().split('id="empty-state"')[1].split("</div>\n")[0]
        self.assertIn("No groups yet.", empty)
        self.assertIn("data-ui-primary", empty)  # "Add group"
        self.assertContains(response, 'class="el-dt-toolbar"', count=1)
        self.assertIn(" hidden", response.content.decode().split('class="el-dt-toolbar"')[1][:120])

    def test_a_filtered_empty_list_never_offers_the_add_action(self):
        self._groups(3)
        response = self._get("?q=nothing-like-this")
        empty = response.content.decode().split('id="empty-state"')[1].split("</a>\n</div>")[0]
        self.assertIn("No results", empty)
        self.assertIn("Try searching by name.", empty)
        self.assertIn("Clear all", empty)
        self.assertNotIn("data-ui-primary", empty)

    def test_pagination_says_what_is_shown(self):
        self._groups(45)
        self.assertContains(self._get(), "1 – 20 of 45 results")
        last = self._get("?p=3")
        self.assertContains(last, "41 – 45 of 45 results")
        self.assertContains(last, 'rel="prev"')
        self.assertNotContains(last, 'rel="next"')  # Next is disabled at the end
        self.assertContains(self._get("?per=50"), "1 – 45 of 45 results")
        choices = self._get().context["ui_per_choices"]
        self.assertEqual([choice["n"] for choice in choices], [20, 50, 100])

    def test_a_search_or_filter_swaps_only_the_results(self):
        self._groups(3)
        response = self.client.get(self.url, {"q": "Editor"}, headers={"HX-Request": "true", "HX-Target": "ui-results"})
        body = response.content.decode()
        self.assertTrue(body.lstrip().startswith('<div id="ui-results"'))
        for part in ("ui-views", "ui-tools", "ui-pills"):
            self.assertIn(f'id="{part}"', body)  # out of band, to follow the new state
        self.assertNotIn("<html", body)

    def test_the_table_and_its_row_menu(self):
        self._groups(1)
        group = Group.objects.get()
        response = self._get()
        cl = response.context["cl"]
        built = cl.ui_table()
        self.assertEqual([column.kind for column in built.columns], ["check", "key", "status", "number"])
        self.assertEqual([column.role for column in built.columns], ["", "key", "status", "fact"])
        row = built.rows[0]
        self.assertEqual(row.url, reverse("list_test:auth_group_change", args=[group.pk]))
        # The row's "…" is the record's object actions (ui/record_actions.py row_menu), as on its page, loaded when it
        # opens into the list's one menu: the row has only its button.
        self.assertEqual(row.menu_url, reverse("list_test:auth_group_row_menu", args=[group.pk]))
        body = response.content.decode()
        self.assertIn(f'href="{row.url}" data-row-link', body)  # a real link: a middle click opens a tab
        self.assertIn(f'data-row-menu="{row.menu_url}"', body)
        self.assertIn('aria-controls="ui-row-menu"', body)
        self.assertEqual(body.count('id="ui-row-menu"'), 1)
        self.assertNotIn(f'data-copy="{group.pk}"', body)  # not in the page: in the menu, when it opens
        menu = self.client.get(row.menu_url)
        actions = [action for section in menu.context["actions"] for action in section.actions]
        self.assertEqual(
            [str(action.label) for action in actions], ["Open", "Edit group", "View history", "Copy ID", "Delete group"]
        )
        self.assertEqual(actions[1].container, "drawer")
        delete = actions[-1]
        self.assertEqual((delete.url, delete.container, delete.kind), (
            reverse("list_test:auth_group_delete", args=[group.pk]), "dialog", "danger"))
        self.assertContains(menu, f'data-copy="{group.pk}"')
        self.assertContains(menu, 'role="menuitem"')

    def test_the_row_menu_is_only_for_whoever_may_see_the_record(self):
        self._groups(1)
        group = Group.objects.get()
        url = reverse("list_test:auth_group_row_menu", args=[group.pk])
        self.client.force_login(_user("nobody", is_staff=True))
        self.assertIn(self.client.get(url).status_code, (403, 404))
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)  # to the sign-in page
        self.client.force_login(_user("boss2", is_staff=True, is_superuser=True))
        self.assertEqual(self.client.get(reverse("list_test:auth_group_row_menu", args=[group.pk + 99])).status_code, 404)

    def test_the_query_count_does_not_grow_with_the_rows(self):
        owner = _user("owner")
        kind = ContentType.objects.get_for_model(Group)
        url = reverse("rail_test:admin_logentry_changelist")

        def entries(count):
            LogEntry.objects.bulk_create(
                LogEntry(user=owner, content_type=kind, object_id=str(i), object_repr=f"Group {i}", action_flag=ADDITION)
                for i in range(count)
            )
            self.client.get(url)  # warm caches (content types, sessions)
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.client.get(url).status_code, 200)
            self._last = queries.captured_queries
            return len(queries)

        few = entries(3)
        many = entries(30)
        self.assertEqual(few, many, [query["sql"][:160] for query in self._last])


@override_settings(FORMAT_MODULE_PATH="superapp.apps.admin_portal.ui.formats", USE_TZ=True, TIME_ZONE="UTC")
class ShortDateTests(TestCase):
    """Dates in cells and the rail: the language's own format, without the year when it is this year."""

    def _shown(self, value, language):
        with translation.override(language):
            return str(table.short_date(value)).split(">")[1].split("<")[0]

    def test_this_year_leaves_the_year_out_in_each_language(self):
        this_year = timezone.localdate().year
        moment = timezone.make_aware(dt.datetime(this_year, 12, 10, 23, 59))
        self.assertEqual(self._shown(moment, "en"), "10 Dec, 23:59")
        self.assertEqual(self._shown(moment, "de"), "10.12., 23:59")
        self.assertEqual(self._shown(dt.date(this_year, 12, 10), "en"), "10 Dec")
        self.assertEqual(self._shown(dt.date(this_year, 12, 10), "de"), "10.12.")

    def test_another_year_keeps_it(self):
        moment = timezone.make_aware(dt.datetime(2001, 2, 24, 10, 44))
        self.assertEqual(self._shown(moment, "en"), "24 Feb 2001, 10:44")
        self.assertEqual(self._shown(moment, "de"), "24.02.2001, 10:44")
        with translation.override("en"):
            html = str(table.short_date(moment))
        self.assertIn('datetime="2001-02-24T10:44:00+00:00"', html)
        self.assertIn('title="24 Feb 2001, 10:44"', html)

    def test_the_year_part_comes_out_of_any_format(self):
        self.assertEqual(table.YEAR.sub("", "j M Y, H:i"), "j M, H:i")
        self.assertEqual(table.YEAR.sub("", "d.m.Y, H:i"), "d.m., H:i")
        self.assertEqual(table.YEAR.sub("", "N j, Y, P"), "N j, P")
        self.assertEqual(table.YEAR.sub("", "Y-m-d H:i"), "m-d H:i")


@override_settings(ROOT_URLCONF=URLS)
class RecordPageTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("viewer", is_staff=True, is_superuser=True))
        self.group = Group.objects.create(name="Editor One")

    @override_settings(TIME_ZONE="Europe/Berlin")  # its own zone: a project's TIME_ZONE (Bucharest here) isn't the test's
    def test_a_rail_fieldset_shows_dates_as_cells_do(self):
        moment = timezone.make_aware(dt.datetime(2001, 2, 24, 10, 44))
        entry = LogEntry.objects.create(
            user=_user("author"), content_type=ContentType.objects.get_for_model(Group), object_id="1",
            object_repr="Editors", action_flag=ADDITION, change_message="",
        )  # fmt: skip
        LogEntry.objects.filter(pk=entry.pk).update(action_time=moment)
        response = self.client.get(reverse("aside_test:admin_logentry_change", args=[entry.pk]))
        self.assertEqual(response.status_code, 200)
        rail = response.content.decode().split('class="el-record-rail"')[1]
        # As cells show it (the year: not this one), with its time conversion (UTC an hour earlier in Berlin).
        self.assertIn('datetime="2001-02-24T09:44:00+00:00" tabindex="0">24 Feb 2001, 10:44<span class="el-time-pop"', rail)
        self.assertIn("<span>UTC</span><span>09:44</span><span>24 Feb 2001</span>", rail)
        self.assertIn("Dates", rail)

    def test_header_crumbs_status_and_id(self):
        response = self.client.get(reverse("list_test:auth_group_change", args=[self.group.pk]))
        self.assertEqual(response.status_code, 200)
        crumbs = response.context["ui_page"].crumbs
        self.assertEqual([str(crumb.label) for crumb in crumbs], ["Groups"])  # ancestors only
        self.assertIn("Editor", str(response.context["ui_detail_badge"]))  # the list's status column
        self.assertContains(response, f'<span class="el-mono">{self.group.pk}</span>')  # the line of key facts
        self.assertContains(response, "el-record-rail")


class GalleryTests(TestCase):
    def test_the_data_tables_section(self):
        self.client.force_login(_user("galler", is_staff=True, is_superuser=True))
        response = self.client.get(reverse("admin:ui_gallery"))
        self.assertContains(response, 'id="g-data"')
        self.assertContains(response, "1 – 20 of 844 results")
        self.assertContains(response, "No results")
        self.assertContains(response, "Try searching by name, email or ID.")
        self.assertNotContains(response, 'id="result_list"')  # its sample tables have their own IDs


@override_settings(ROOT_URLCONF=URLS)
class LookupChipTests(TestCase):
    """A lookup no list filter covers (?user__id__exact=12 from a "View all" link) shows as a chip with its ×."""

    def setUp(self):
        self.owner = _user("owner", first_name="Olive")
        kind = ContentType.objects.get_for_model(Group)
        LogEntry.objects.create(user=self.owner, content_type=kind, object_id="1", object_repr="Editors", action_flag=ADDITION)
        self.url = reverse("rail_test:admin_logentry_changelist")

    def _chips(self, user, query):
        self.client.force_login(user)
        response = self.client.get(f"{self.url}?{query}")
        self.assertEqual(response.status_code, 200)
        return response, response.context["cl"]

    def test_a_related_record_by_name_with_a_remove_link(self):
        boss = _user("boss", is_staff=True, is_superuser=True)
        response, cl = self._chips(boss, f"user__id__exact={self.owner.pk}&p=1")
        pill = cl.ui_pills()[0]
        self.assertEqual((pill.title, pill.value, pill.fixed), ("User", str(self.owner), True))
        self.assertNotIn("user__id__exact", pill.remove)
        self.assertNotIn("user__id__exact", cl.ui_clear_filters())
        self.assertTrue(cl.ui_filtered())
        self.assertEqual([item for item in cl.ui_filters() if item.active], [])  # no filter of the list covers it
        self.assertContains(response, "Clear filters")
        self.assertContains(response, f'<span class="el-fpill-value">{self.owner}</span>', html=False)

    def test_a_record_the_person_may_not_view_shows_the_value_as_typed(self):
        reader = _user("reader", is_staff=True)
        reader.user_permissions.add(Permission.objects.get(codename="view_logentry"))
        _, cl = self._chips(get_user_model().objects.get(pk=reader.pk), f"user__id__exact={self.owner.pk}")
        pill = cl.ui_pills()[0]
        self.assertEqual((pill.title, pill.value), ("User", str(self.owner.pk)))

    def test_choices_and_operators_in_words(self):
        boss = _user("chief", is_staff=True, is_superuser=True)
        _, cl = self._chips(boss, "action_flag__exact=1&object_id__gte=1")
        found = {pill.title: pill.value for pill in cl.ui_pills() if pill.fixed}
        self.assertEqual(found, {"Action flag": "Addition", "Object id": "≥ 1"})


class RecordIdTests(TestCase):
    """The admin's own ID row (a public ID) replaces the primary key in the rail and the header chip."""

    def _admin(self, rows):
        admin = type("A", (), {"get_ui_details": lambda self, request, obj: rows})()
        return admin

    def test_an_own_id_row_wins(self):
        obj = Group(pk=7, name="Editors")
        own = [DetailRow("ID", "grp_7XQ", mono=True, copy=True), DetailRow("Name", "Editors")]
        self.assertEqual(record.record_id(self._admin(own), None, obj), "grp_7XQ")
        self.assertEqual(record.own_id(own), "grp_7XQ")
        self.assertIsNone(record.own_id([DetailRow("Name", "Editors")]))
        self.assertEqual(record.record_id(self._admin([]), None, obj), 7)
