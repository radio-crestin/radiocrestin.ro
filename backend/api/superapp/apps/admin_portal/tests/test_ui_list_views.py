"""The theme's list, Stripe's current pattern (ui/list_views.py, ui/filters/, ui/columns.py, ui/list_export.py): the
Filter popover's filters as plain Django lookups (and only those), their pills, related records named only for whoever
may view them; saved views as tabs, saved, renamed, deleted and ordered per person; Table settings; the row's Edit;
and the export's date range, columns, UTC dates and streamed CSV."""

import datetime as dt
from unittest import mock
import json

from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from ..ui import list_export, table
from ..ui.columns import COLUMNS_FIELD
from ..ui.filters import fields as filter_fields
from ..ui.models import ColumnChoice, SavedView
from .urls_list import filter_site

URLS = "superapp.apps.admin_portal.tests.urls_list"
CONTAINER = {"HX-Request": "true", "X-UI-Container": "dialog"}


def _user(name, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    return user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})


def _viewer(name, *codenames):
    user = _user(name, is_staff=True)
    user.user_permissions.add(*Permission.objects.filter(codename__in=codenames))
    return get_user_model().objects.get(pk=user.pk)  # a fresh permission cache


class LogRows:
    """Log entries over the last weeks: additions, changes and a deletion, by one user."""

    def make_rows(self):
        self.owner = _user("owner", is_staff=True)
        kind = ContentType.objects.get_for_model(Group)
        now = timezone.now()
        rows = [
            ("Editors", ADDITION, now - dt.timedelta(hours=1)),
            ("Readers", ADDITION, now - dt.timedelta(days=3)),
            ("=HYPERLINK(1)", CHANGE, now - dt.timedelta(days=10)),
            ("Old", DELETION, now - dt.timedelta(days=40)),
        ]
        for name, flag, when in rows:
            entry = LogEntry.objects.create(user=self.owner, content_type=kind, object_id="1", object_repr=name,
                                            action_flag=flag, change_message="")  # fmt: skip
            LogEntry.objects.filter(pk=entry.pk).update(action_time=when)

    def url(self, query=""):
        return reverse("filter_test:admin_logentry_changelist") + query


@override_settings(ROOT_URLCONF=URLS)
class FilterTests(LogRows, TestCase):
    def setUp(self):
        self.make_rows()
        self.boss = _user("boss", is_staff=True, is_superuser=True)
        self.client.force_login(self.boss)

    def _cl(self, query=""):
        return self.client.get(self.url(query)).context["cl"]

    def test_bare_names_get_the_theme_filters(self):
        kinds = [(item.title, item.kind) for item in self._cl().ui_filters()]
        self.assertEqual(
            kinds,
            [("Action time", "date"), ("ID", "number"), ("Action flag", "choice"), ("User", "related"), ("Object repr", "text")],
        )
        self.assertEqual(filter_fields.upgrade(LogEntry, "action_time"), ("action_time", filter_fields.DateFilter))
        self.assertEqual(filter_fields.upgrade(LogEntry, "user"), ("user", filter_fields.RelatedFilter))

    def test_off_keeps_djangos_filters(self):
        admin = filter_site._registry[LogEntry]
        admin.ui_filters = False
        try:
            kinds = {item.kind for item in self._cl().ui_filters()}
        finally:
            del admin.ui_filters
        self.assertTrue(kinds <= {"links", "form"})

    def test_dates_are_plain_lookups_with_words(self):
        today = timezone.localdate()
        week = (today - dt.timedelta(days=6)).isoformat()
        cl = self._cl(f"?action_time__date__gte={week}")
        self.assertEqual(cl.result_count, 2)
        pill = cl.ui_pills()[0]
        self.assertEqual((pill.title, pill.value), ("Action time", "Last 7 days"))
        start, end = today - dt.timedelta(days=12), today - dt.timedelta(days=5)
        between = self._cl(f"?action_time__date__gte={start.isoformat()}&action_time__date__lte={end.isoformat()}")
        self.assertEqual(between.result_count, 1)
        self.assertIn("→", between.ui_pills()[0].value)

    def test_choices_numbers_and_text(self):
        cl = self._cl(f"?action_flag__in={ADDITION},{DELETION}")
        self.assertEqual(cl.result_count, 3)
        self.assertEqual(cl.ui_pills()[0].value, "Addition, Deletion")
        first = LogEntry.objects.order_by("pk").first().pk
        self.assertEqual(self._cl(f"?id__gt={first}").result_count, 3)
        text = self._cl("?object_repr__icontains=read")
        self.assertEqual(text.result_count, 1)
        self.assertEqual(text.ui_pills()[0].value, "contains “read”")

    def test_a_bad_value_is_djangos_error_page_not_a_crash(self):
        response = self.client.get(self.url("?id__gte=abc"))
        self.assertRedirects(response, self.url("?e=1"), fetch_redirect_response=False)

    def test_only_lookups_the_admin_allows(self):
        # Never request.GET as filter keywords: a lookup through a relation no filter names is refused.
        response = self.client.get(self.url("?user__password__startswith=p"))
        self.assertEqual(response.status_code, 400)

    def test_related_records_are_named_for_whoever_may_view_them(self):
        query = f"?user__id__in={self.owner.pk}"
        self.assertEqual(self._cl(query).ui_pills()[0].value, str(self.owner))
        reader = _viewer("reader", "view_logentry")
        self.client.force_login(reader)
        idle = self._cl()
        self.assertNotIn("related", [item.kind for item in idle.ui_filters()])  # not offered
        applied = self._cl(query)
        pill = applied.ui_pills()[0]
        self.assertEqual((pill.title, pill.value), ("User", str(self.owner.pk)))  # as typed, never the name
        self.assertEqual(applied.result_count, 4)
        state = next(item for item in applied.ui_filters() if item.kind == "related").state
        self.assertEqual((state["listed"], state["searchable"]), ([], False))

    def test_related_records_are_searched_with_djangos_autocomplete(self):
        item = next(item for item in self._cl().ui_filters() if item.kind == "related")
        self.assertTrue(item.search_url.startswith(reverse("filter_test:autocomplete")))
        found = self.client.get(f"{item.search_url}&term=own").json()
        self.assertEqual([row["text"] for row in found["results"]], [str(self.owner)])

    def test_the_popover_and_pills_render(self):
        body = self.client.get(self.url(f"?action_flag__in={ADDITION}")).content.decode()
        self.assertIn('x-data="elFilterPop"', body)
        self.assertIn("1 filter", body)
        self.assertIn('class="el-fpill is-applied"', body)
        self.assertIn("Clear filters", body)

    def test_queries_stay_flat_with_filters(self):
        def count():
            with CaptureQueriesContext(connection) as queries:
                self.client.get(self.url(f"?action_flag__in={ADDITION},{CHANGE}&user__id__in={self.owner.pk}"))
            return len(queries)

        count()  # the first request reads the site's settings once
        few = count()
        kind = ContentType.objects.get_for_model(Group)
        for index in range(8):
            LogEntry.objects.create(user=self.owner, content_type=kind, object_id=str(index), object_repr=f"Row {index}",
                                    action_flag=ADDITION, change_message="")  # fmt: skip
        self.assertEqual(count(), few)


@override_settings(ROOT_URLCONF=URLS)
class SavedViewTests(LogRows, TestCase):
    def setUp(self):
        self.make_rows()
        self.me = _user("me", is_staff=True, is_superuser=True)
        self.client.force_login(self.me)

    def _save(self, query, name="Big ones", **headers):
        return self.client.post(self.url(query), {"_ui_view": "save", "name": name}, headers=headers)

    def test_tabs_without_counts_and_overflow(self):
        cl = self.client.get(self.url()).context["cl"]
        tabs = cl.ui_tabs()
        self.assertEqual([(t.label, t.key, t.more, t.count) for t in tabs],
                         [("All", "", False, None), ("Additions", "additions", False, None), ("Deletions", "gone", True, None)])  # fmt: skip
        self.assertTrue(tabs[0].current)
        current = self.client.get(self.url(f"?action_flag__exact={ADDITION}&view=additions")).context["cl"]
        self.assertEqual(current.ui_current_tab().label, "Additions")
        self.assertFalse(current.ui_dirty())

    def test_a_link_naming_a_view_opens_it(self):
        response = self.client.get(self.url("?view=gone"))
        self.assertRedirects(response, self.url(f"?action_flag__exact={DELETION}&view=gone"), fetch_redirect_response=False)

    def test_save_as_appears_when_the_view_changes(self):
        dirty = self.client.get(self.url(f"?action_flag__exact={ADDITION}&view=additions&q=Edit"))
        self.assertTrue(dirty.context["cl"].ui_dirty())
        self.assertContains(dirty, "Save as")
        self.assertNotContains(self.client.get(self.url()), "el-vsave-btn")

    def test_saving_a_view(self):
        response = self._save("?q=Edit&p=2&o=1")
        view = SavedView.objects.get()
        self.assertEqual((view.user, view.page, view.name, view.query), (self.me, "admin.logentry", "Big ones", "q=Edit"))
        self.assertRedirects(response, self.url(f"?q=Edit&view=s{view.pk}"), status_code=303, fetch_redirect_response=False)
        page = self.client.get(self.url(f"?q=Edit&view=s{view.pk}")).context["cl"]
        self.assertEqual(page.ui_current_tab().label, "Big ones")
        self.assertEqual(page.result_count, 1)

    def test_saving_with_htmx_moves_the_list_to_the_view(self):
        response = self._save("?q=Read", **{"HX-Request": "true"})
        location = json.loads(response["HX-Location"])
        self.assertEqual((location["target"], location["swap"]), ("#ui-results", "outerHTML"))
        self.assertIn("view=s", location["path"])

    def test_a_view_needs_a_name_and_a_change(self):
        self.assertEqual(self._save("?q=Read", name="  ").status_code, 400)
        self.assertEqual(self._save("?p=2").status_code, 400)  # nothing but the page: nothing to keep
        self.assertFalse(SavedView.objects.exists())

    def test_views_are_per_person(self):
        other = _user("other", is_staff=True, is_superuser=True)
        theirs = SavedView.objects.create(user=other, page="admin.logentry", name="Theirs", query="q=x")
        tabs = self.client.get(self.url()).context["cl"].ui_tabs()
        self.assertNotIn("Theirs", [tab.label for tab in tabs])
        self.client.post(self.url(), {"_ui_view": "rename", "pk": theirs.pk, "name": "Mine now"})
        self.client.post(self.url(), {"_ui_view": "delete", "pk": theirs.pk})
        theirs.refresh_from_db()
        self.assertEqual(theirs.name, "Theirs")
        opened = self.client.get(self.url(f"?view=s{theirs.pk}")).context["cl"]
        self.assertEqual(opened.result_count, 4)  # someone else's view applies nothing

    def test_rename_delete_and_order(self):
        first = SavedView.objects.create(user=self.me, page="admin.logentry", name="One", query="q=a", position=1)
        second = SavedView.objects.create(user=self.me, page="admin.logentry", name="Two", query="q=b", position=2)
        self.client.post(self.url(), {"_ui_view": "rename", "pk": first.pk, "name": "First"})
        first.refresh_from_db()
        self.assertEqual(first.name, "First")
        ordered = self.client.post(self.url(), {"_ui_view": "order", "pk": [second.pk, first.pk]})
        self.assertEqual(ordered.status_code, 204)
        self.assertEqual(list(SavedView.objects.values_list("name", flat=True)), ["Two", "First"])
        shown = self.url(f"?q=b&view=s{second.pk}")
        gone = self.client.post(self.url(), {"_ui_view": "delete", "pk": second.pk, "next": shown})
        self.assertRedirects(gone, self.url(), status_code=303, fetch_redirect_response=False)  # its tab is gone: All
        elsewhere = self.client.post(self.url(), {"_ui_view": "delete", "pk": first.pk, "next": "https://evil.example/"})
        self.assertRedirects(elsewhere, self.url(), status_code=303, fetch_redirect_response=False)
        self.assertFalse(SavedView.objects.exists())

    def test_posts_need_csrf_and_view_permission(self):
        guarded = Client(enforce_csrf_checks=True)
        guarded.force_login(self.me)
        self.assertEqual(guarded.post(self.url("?q=x"), {"_ui_view": "save", "name": "x"}).status_code, 403)
        stranger = _viewer("stranger")
        self.client.force_login(stranger)
        self.assertEqual(self._save("?q=x").status_code, 403)
        self.assertFalse(SavedView.objects.exists())


@override_settings(ROOT_URLCONF="superapp.apps.admin_portal.tests.urls")
class TableSettingsTests(TestCase):
    def setUp(self):
        self.user = _user("settings", is_staff=True, is_superuser=True)
        self.client.force_login(self.user)
        Group.objects.create(name="Editors")
        self.url = reverse("columns_test:auth_group_changelist")

    def test_order_and_wrap_apply_at_once(self):
        response = self.client.post(
            self.url,
            {COLUMNS_FIELD: "1", "columns": ["name", "member_count", "id"], "order": ["name", "id", "member_count"], "wrap": "1"},
            headers={"X-UI-Instant": "1"},
        )
        self.assertEqual(response.status_code, 204)
        choice = ColumnChoice.objects.get(user=self.user)
        self.assertEqual((choice.order, choice.wrap), (["name", "id", "member_count"], True))
        body = self.client.get(self.url).content.decode()
        self.assertLess(body.index("column-id"), body.index("column-member_count"))
        self.assertIn("is-wrap", body)

    def test_reset_to_default(self):
        ColumnChoice.objects.create(user=self.user, page="auth.group", hidden=["member_count"], order=["id"], wrap=True)
        self.client.post(self.url, {COLUMNS_FIELD: "1", "reset": "1"}, headers={"X-UI-Instant": "1"})
        self.assertFalse(ColumnChoice.objects.exists())


@override_settings(ROOT_URLCONF=URLS)
class TickBoxTests(LogRows, TestCase):
    """Stripe's list: the tick boxes are always there, in the header and every row (not on hover only)."""

    def test_every_row_and_the_header_have_their_box(self):
        from pathlib import Path  # noqa: PLC0415

        self.make_rows()
        self.client.force_login(_user("ticker", is_staff=True, is_superuser=True))
        body = self.client.get(self.url()).content.decode()
        table = body.split('id="result_list"')[1].split("</table>")[0]
        self.assertIn('id="action-toggle"', table)
        self.assertEqual(table.count('name="_selected_action"'), LogEntry.objects.count())
        self.assertNotIn("has-sel", table.split(">")[0])  # nothing ticked yet, and nothing waits for it
        css = (Path(__file__).resolve().parent.parent / "static/admin_portal/theme/ui.css").read_text()
        self.assertNotIn(".has-check:not(.has-sel)", css)  # no rule hides them until hover or a tick


class KeyHintTests(SimpleTestCase):
    """No key hints in buttons where there is no keyboard (checked in the built CSS)."""

    def test_button_key_hints_hide_without_a_keyboard(self):
        from pathlib import Path  # noqa: PLC0415

        css = (Path(__file__).resolve().parent.parent / "static/admin_portal/theme/ui.css").read_text()
        self.assertIn("@media (max-width:639.98px),(hover:none){.el-btn kbd{display:none}}", css)


class WideTableTests(SimpleTestCase):
    """Stripe's Transactions table: natural column widths (long text cut at 300 px, an email at 250, the whole value
    as the title), the "…" column taking what is left, a 40 px header and 44 px rows (checked in the built CSS)."""

    def setUp(self):
        from pathlib import Path  # noqa: PLC0415

        self.css = (Path(__file__).resolve().parent.parent / "static/admin_portal/theme/ui.css").read_text()

    def test_long_text_is_cut_with_its_whole_value_as_the_title(self):
        html, title = table._clipped("Annual report export for the whole team")
        self.assertEqual(str(html), '<span class="el-dt-clip">Annual report export for the whole team</span>')
        self.assertEqual(title, "Annual report export for the whole team")
        html, title = table._clipped("ines.rossi54@yahoo.com")
        self.assertIn('class="el-dt-clip is-email"', str(html))
        html, _title = table._clipped("<b>x</b>")
        self.assertIn("&lt;b&gt;", str(html))  # what a person typed stays text

    def test_the_built_table(self):
        self.assertIn(".el-dt-clip{text-overflow:ellipsis;vertical-align:top;max-width:300px", self.css)
        self.assertIn(".el-dt-clip.is-email{max-width:250px}", self.css)
        # The columns keep their natural width; the row menu's column takes the rest, as Stripe's spacer column does.
        self.assertIn(".el-dt .el-dt-menu{text-align:right;white-space:nowrap;width:100%", self.css)

    def test_a_link_button_is_a_link_also_on_an_anchor(self):
        self.assertIn("a.el-btn:not(.el-btn-primary,.el-btn-danger,.el-btn-dangerous,.el-btn-link){color:var(--text)}", self.css)

    def test_every_column_type_as_stripes(self):
        chip = self.css.split(".el-dt tbody .el-mono{", 1)[1].split("}", 1)[0]  # IDs and numbers: Stripe's chip
        for part in ("border:1px solid var(--border)", "background:var(--bg-sub)", "color:var(--text-2)", "font-size:12px"):
            self.assertIn(part, chip)
        self.assertIn(".el-dt-empty{color:var(--text)}", self.css)  # "—" in the text's colour
        pill = self.css.split(".el-pill{", 1)[1].split("}", 1)[0]
        self.assertIn("font-weight:var(--font-weight-normal)", pill)  # badges 12/16 400
        self.assertIn("height:40px;color:var(--text-2)", self.css.split(".el-dt thead th{", 1)[1].split("}", 1)[0])


@override_settings(ROOT_URLCONF=URLS)
class ClippedCellTests(LogRows, TestCase):
    def setUp(self):
        self.make_rows()
        self.client.force_login(_user("clipper", is_staff=True, is_superuser=True))

    def test_the_key_cell_is_cut_with_its_title(self):
        body = self.client.get(self.url()).content.decode()
        self.assertIn('title="Editors"', body)
        self.assertIn('<span class="el-dt-clip">Editors</span>', body)


@override_settings(ROOT_URLCONF=URLS)
class SectionTests(LogRows, TestCase):
    """`ui_section`: lists as one section (Stripe's Transactions): its title, a tab per list the person may view."""

    SECTION = ("Activity", ("admin.logentry", "auth.user"))

    def setUp(self):
        self.make_rows()
        admin = filter_site._registry[LogEntry]
        patcher = mock.patch.object(type(admin), "ui_section", self.SECTION, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_title_and_the_tabs(self):
        self.client.force_login(_user("sectioned", is_staff=True, is_superuser=True))
        body = self.client.get(self.url()).content.decode()
        self.assertIn('<h1 class="el-title" data-guide="page-title">Activity</h1>', body)
        tabs = body.split('<nav class="el-stabs" aria-label="Activity">')[1].split("</nav>")[0]
        self.assertIn(f'href="{self.url()}" aria-current="page">Log entries</a>', tabs)
        self.assertIn(f'href="{reverse("filter_test:auth_user_changelist")}">Users</a>', tabs)

    def test_only_the_lists_the_person_may_view(self):
        user = _user("logreader", is_staff=True)
        user.user_permissions.add(Permission.objects.get(codename="view_logentry"))
        self.client.force_login(user)
        body = self.client.get(self.url()).content.decode()
        self.assertNotIn("el-stabs", body)  # one list left: no tabs, its own title
        self.assertIn('data-guide="page-title">Log entries</h1>', body)


class PhoneHeaderTests(SimpleTestCase):
    """The list's header at 390 px: Stripe's one-row header with a compact "+", tabs that fade where more are hidden,
    a search placeholder that ends in "…" (checked in the built files)."""

    def setUp(self):
        from pathlib import Path  # noqa: PLC0415

        theme = Path(__file__).resolve().parent.parent / "static/admin_portal/theme"
        self.css = (theme / "ui.css").read_text()
        self.js = (theme / "ui.js").read_text()

    def test_the_header_keeps_title_and_actions_on_one_row(self):
        self.assertIn(".el-dt-page .el-ph{flex-wrap:nowrap", self.css)
        self.assertIn(".el-dt-page .el-ph-actions [data-ui-primary]{gap:0;width:40px;padding:0;font-size:0}", self.css)  # square at 40 px
        self.assertIn(".el-btn-square{width:40px;height:40px}", self.css)  # the header's icon buttons too

    def test_tabs_fade_where_more_are_hidden(self):
        for side in ("end", "start", "start\\ end"):
            self.assertIn(f".el-vtabs[data-fade={side}]", self.css)
        self.assertIn("dataset.fade", self.js)

    def test_touch_screens_get_44_px_hit_areas_that_dont_overlap(self):
        coarse = [part.split("}}", 1)[0] for part in self.css.split("@media (pointer:coarse){")[1:]]
        rules = "}".join(coarse)
        hit = 'content:"";width:max(100%,44px);height:max(100%,44px);position:absolute;top:50%;left:50%'
        self.assertIn(f".el-btn:after{{{hit}", rules)  # icon buttons, the compact "+", chevrons, the row's "…"
        self.assertIn(f".el-vtab:after,.el-vsave-btn:after{{{hit}", rules)  # the tabs
        self.assertIn(".el-vtabs{margin:-3px;padding:3px}", rules)  # the tabs' areas aren't cut by their scroller
        self.assertIn(".el-ph-actions{gap:12px}", rules)  # 32 px buttons: 12 px apart
        self.assertIn(".el-dt-pages,.el-dt-quick{gap:16px}", rules)  # 28 px buttons: 16 px apart
        self.assertIn(".el-dt{--row-h:44px}", rules)  # rows tall enough for the tick boxes' areas
        self.assertIn(".el-dt-box,.el-dt-box .el-hit{min-width:44px;min-height:44px", rules)

    def test_the_search_placeholder_ends_in_an_ellipsis(self):
        self.assertIn("text-overflow:ellipsis", self.css.split(".el-dt-search .el-input{", 1)[1].split("}", 1)[0])


@override_settings(ROOT_URLCONF=URLS)
class TableLookTests(LogRows, TestCase):
    """Stripe's table: "‹ ›" and "1 – 4 of 4 results", ⇅ on sortable headers, amounts right-aligned, "—" when empty."""

    def setUp(self):
        self.make_rows()
        self.boss = _user("looker2", is_staff=True, is_superuser=True)
        self.client.force_login(self.boss)

    def test_the_pagination(self):
        body = self.client.get(self.url()).content.decode()
        pager = body.split('class="el-dt-pager"')[1].split("</nav>")[0]
        self.assertIn("1 – 4 of 4 results", pager)
        self.assertEqual(pager.count("disabled"), 2)  # one page: ‹ and › are both disabled
        self.assertNotIn("Viewing", pager)

    def test_sortable_headers(self):
        body = self.client.get(self.url("?o=1")).content.decode()
        head = body.split("<thead>")[1].split("</thead>")[0]
        self.assertIn('aria-sort="ascending"', head)
        self.assertIn("el-dt-arrow is-idle", head)  # ⇅ on the others, shown on hover

    def test_amounts_and_empty_cells(self):
        request = RequestFactory().get("/")
        request.user = self.boss
        admin = filter_site._registry[LogEntry]
        cl = admin.get_changelist_instance(request)
        self.assertTrue(table.is_numeric(cl, "id", table.NUMBER))
        self.assertFalse(table.is_numeric(cl, "id", table.KEY))  # an ID is no amount
        self.assertFalse(table.is_numeric(cl, "object_repr", table.KEY))
        self.assertEqual(str(admin.get_empty_value_display()), "—")


@override_settings(ROOT_URLCONF=URLS)
class RowEditTests(LogRows, TestCase):
    def setUp(self):
        self.make_rows()

    def _cl(self, user):
        request = RequestFactory().get("/")
        request.user = user
        return filter_site._registry[LogEntry].get_changelist_instance(request), request

    def test_edit_opens_the_drawer_for_whoever_may_change(self):
        entry = LogEntry.objects.first()
        boss = _user("chief", is_staff=True, is_superuser=True)
        cl, request = self._cl(boss)
        self.assertTrue(table.row_edit(cl, request, entry, "/x/1/change/").endswith("/x/1/change/?_edit=1"))
        cl, request = self._cl(_viewer("looker", "view_logentry"))
        self.assertEqual(table.row_edit(cl, request, entry, "/x/1/change/"), "")


@override_settings(ROOT_URLCONF=URLS)
class ExportTests(LogRows, TestCase):
    def setUp(self):
        self.make_rows()
        self.boss = _user("exporter", is_staff=True, is_superuser=True)
        self.client.force_login(self.boss)
        self.export = reverse("filter_test:admin_logentry_export")

    def _post(self, query="", **data):
        fields = {"logentryresource_object_repr": "on", "logentryresource_action_time": "on"}
        return self.client.post(self.export + query, {"format": "0", "resource": "0", **fields, **data})

    def _csv(self, response):
        return b"".join(response.streaming_content).decode().splitlines()

    def test_the_dialog(self):
        body = self.client.get(self.export, headers=CONTAINER).content.decode()
        self.assertIn("data-ui-frame", body)
        for words in ("Time zone", "Date range", "Last 7 days", "Current month", "Custom", "All columns", "Who and when"):
            self.assertIn(words, body)
        self.assertIn(f"{timezone.get_current_timezone().key} (UTC+", body)
        self.assertIn("el-xp-c", body)  # Stripe's anatomy: white header and footer, grey body
        self.assertIn('class="el-xp-names"', body)  # the columns listed as text under the preset
        today = timezone.localdate()
        self.assertIn(list_export.short_range(today - dt.timedelta(days=6), today, today), body)

    def test_a_date_range_on_top_of_the_view(self):
        week = self._csv(self._post(ui_range="last_7_days"))
        self.assertEqual(len(week), 3)  # the header and two rows
        both = self._csv(self._post(f"?action_flag__in={ADDITION}", ui_range="last_4_weeks"))
        self.assertEqual(len(both), 3)
        today = timezone.localdate()
        custom = self._csv(self._post(ui_range="custom", ui_range_start=(today - dt.timedelta(days=45)).isoformat(),
                                      ui_range_end=(today - dt.timedelta(days=20)).isoformat()))  # fmt: skip
        self.assertEqual(len(custom), 2)
        self.assertIn("Old", custom[1])
        everything = self._csv(self._post(ui_range="all"))
        self.assertEqual(len(everything), 5)

    def test_dates_in_the_chosen_time_zone_and_cells_guarded(self):
        newest = LogEntry.objects.order_by("-action_time").first()
        zone = timezone.get_current_timezone()
        local = self._csv(self._post(ui_range="all"))  # the project's zone by default (Stripe)
        self.assertIn(f"action_time ({zone.key})", local[0])
        self.assertIn(newest.action_time.astimezone(zone).strftime("%Y-%m-%d %H:%M"), "\n".join(local))
        utc = self._csv(self._post(ui_range="all", ui_tz="utc"))
        self.assertIn("action_time (UTC)", utc[0])
        self.assertIn(newest.action_time.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M"), "\n".join(utc))
        self.assertIn("'=HYPERLINK(1)", "\n".join(utc))  # a formula is text in a spreadsheet

    def test_other_formats_also_say_their_zone(self):
        response = self._post(ui_range="all", format="2", ui_tz="utc")  # JSON
        self.assertIn("(UTC)", response.content.decode())

    def test_the_export_is_recorded(self):
        from ..audit.models import AuditEvent  # noqa: PLC0415

        self._csv(self._post(ui_range="today"))
        event = AuditEvent.objects.get(action="data.export")
        self.assertEqual((event.details["range"], event.details["rows"]), ("today", 1))
        self.assertEqual(event.details["time_zone"], timezone.get_current_timezone().key)
