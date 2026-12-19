"""Dashboards (ui/dashboard/): the widget registry, each person's arrangement, the toolbar's filters, a widget's
fragment (permission, cache, ETag), the "Add charts" catalogue, keeping an arrangement, and the page."""

import datetime as dt
import json
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.db import connection
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from superapp.urls import urlpatterns as project_urlpatterns

from ..models import DashboardLayout
from ..package import here
from ..ui.dashboard import DashboardPage, register_dashboard_params, register_widget, unregister_widget
from ..ui.dashboard import layouts, periods
from ..ui.dashboard.filters import DashboardFilters, allowed_intervals
from ..ui.dashboard.registry import defaults, permitted, registered

PAGE = "tests-dash"
HTMX = {"HTTP_HX_REQUEST": "true"}
DIALOG = {**HTMX, "HTTP_X_UI_CONTAINER": "dialog"}  # a request from R1's container (ui/containers.py)
CALLS: list[str] = []


class TestDashboardPage(DashboardPage):
    title = "Test dashboard"
    dashboard = PAGE


def _sites():
    from ..sites import superapp_admin_site

    return superapp_admin_site


urlpatterns = [
    path("test-dashboard/", _sites().admin_view(TestDashboardPage.as_view()), name="test_dashboard"),
    *project_urlpatterns,
]


def _user(name, *permissions, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    user = user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, "is_staff": True, **flags})
    for codename in permissions:
        user.user_permissions.add(Permission.objects.get(content_type__app_label="auth", codename=codename))
    return user_model.objects.get(pk=user.pk)


def _count(query):
    CALLS.append(query.filters["interval"])
    return {"value": len(CALLS)}


def _register():
    register_widget("signups", "Sign-ups", page=PAGE, group="People", kind="chart", default=True, compute=_count,
                    render=lambda data, q: format_html("<b>{}</b>", data["value"]))  # fmt: skip
    register_widget("groups", "Groups", page=PAGE, group="People", kind="list", span=3, default=True,
                    compute=lambda q: [], permission="auth.view_group", filtered=False)  # fmt: skip
    register_widget("audit", "Audit", page=PAGE, group="Security", kind="chart", span=3,
                    compute=lambda q: None, permission="auth.view_permission")  # fmt: skip


def _unregister():
    for widget in registered(PAGE):
        unregister_widget(PAGE, widget.slug)


class _Dashboard(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        _register()

    @classmethod
    def tearDownClass(cls):
        _unregister()
        super().tearDownClass()

    def setUp(self):
        cache.clear()
        CALLS.clear()


class RegistryTests(_Dashboard):
    def test_spans_heights_and_kinds_are_checked(self):
        with self.assertRaises(ValueError):
            register_widget("wide", "Wide", page=PAGE, span=5, compute=lambda q: 1)
        with self.assertRaises(ValueError):
            register_widget("tall", "Tall", page=PAGE, rows=4, compute=lambda q: 1)
        for span in (2, 3, 4, 6):  # a third, a half, two thirds, the row
            register_widget("sized", "Sized", page=PAGE, span=span, rows=span // 2, compute=lambda q: 1)
        unregister_widget(PAGE, "sized")
        with self.assertRaises(ValueError):
            register_widget("pie", "Pie", page=PAGE, kind="pie", compute=lambda q: 1)

    def test_empty_text_is_words_or_a_callable_of_the_data(self):
        # Checked when registered, not the first time a card has nothing to show.
        for wrong in (lambda: "x", lambda data, query: "x"):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                register_widget("worded", "Worded", page=PAGE, compute=lambda q: 1, empty_text=wrong)
        words = register_widget("worded", "Worded", page=PAGE, compute=lambda q: 1, empty_text="No new messages")
        self.assertEqual(words.empty_words(None), "No new messages")
        said = register_widget("worded", "Worded", page=PAGE, compute=lambda q: 1,
                               empty_text=lambda data, unit="h": f"None in {data} {unit}")  # fmt: skip
        self.assertEqual(said.empty_words(24), "None in 24 h")
        self.assertEqual(register_widget("worded", "Worded", page=PAGE, compute=lambda q: 1).empty_words(None), "")
        unregister_widget(PAGE, "worded")

    def test_a_widget_the_person_may_not_see_is_left_out(self):
        request = RequestFactory().get("/")
        request.user = _user("clerk", "view_group")
        self.assertEqual(list(permitted(request, PAGE)), ["signups", "groups"])
        request.user = _user("boss", is_superuser=True)
        self.assertEqual(list(permitted(request, PAGE)), ["signups", "groups", "audit"])

    def test_defaults_are_the_marked_ones_else_all(self):
        request = RequestFactory().get("/")
        request.user = _user("boss", is_superuser=True)
        widgets = permitted(request, PAGE)
        self.assertEqual(defaults(widgets), ["signups", "groups"])
        self.assertEqual(defaults({"audit": widgets["audit"]}), ["audit"])


class LayoutTests(_Dashboard):
    def setUp(self):
        super().setUp()
        self.user = _user("boss", is_superuser=True)

    def _arrangement(self, user):
        request = RequestFactory().get("/")
        request.user = user
        return layouts.arrangement(request, PAGE, permitted(request, PAGE))

    def test_nobody_saved_yet_the_defaults(self):
        self.assertEqual(self._arrangement(self.user), ["signups", "groups"])

    def test_saved_slugs_in_order_and_unknown_or_forbidden_ones_drop_out(self):
        layouts.save(self.user, PAGE, ["audit", "gone", "signups", "audit"])
        self.assertEqual(DashboardLayout.objects.get(user=self.user, page=PAGE).layout, ["audit", "gone", "signups"])
        self.assertEqual(self._arrangement(self.user), ["audit", "signups"])
        clerk = _user("clerk", "view_group")
        layouts.save(clerk, PAGE, ["audit", "groups"])
        self.assertEqual(self._arrangement(clerk), ["groups"])

    def test_an_empty_dashboard_stays_empty(self):
        layouts.save(self.user, PAGE, [])
        self.assertEqual(self._arrangement(self.user), [])

    def test_choosing_keeps_the_places_of_the_kept_ones(self):
        self.assertEqual(layouts.choose(["a", "b", "c"], ["c", "d", "a"]), ["a", "c", "d"])

    def _sizes(self, user):
        request = RequestFactory().get("/")
        request.user = user
        return layouts.sizes(request, PAGE)

    def test_a_resized_card_keeps_its_size_and_its_place(self):
        self.assertEqual(self._sizes(self.user), {})
        layouts.resize(self.user, PAGE, "groups", 6, 2, ["signups", "groups"])  # never saved: the defaults as shown
        self.assertEqual(DashboardLayout.objects.get(user=self.user, page=PAGE).layout,
                         ["signups", {"slug": "groups", "span": 6, "rows": 2}])  # fmt: skip
        self.assertEqual(self._arrangement(self.user), ["signups", "groups"])
        self.assertEqual(self._sizes(self.user), {"groups": (6, 2)})
        layouts.save(self.user, PAGE, ["groups", "audit", "signups"])  # moved: the size goes with the card
        self.assertEqual(self._arrangement(self.user), ["groups", "audit", "signups"])
        self.assertEqual(self._sizes(self.user), {"groups": (6, 2)})
        layouts.save(self.user, PAGE, ["audit"])  # removed: its size goes too
        layouts.save(self.user, PAGE, ["audit", "groups"])
        self.assertEqual(self._sizes(self.user), {})

    def test_sizes_are_checked_and_rows_saved_before_sizes_or_heights_still_read(self):
        for span, rows in ((5, 1), (2, 4)):
            with self.assertRaises(ValueError):
                layouts.resize(self.user, PAGE, "groups", span, rows, ["groups"])
        DashboardLayout.objects.create(user=self.user, page=PAGE, layout=[
            "groups", {"slug": "signups", "span": 4}, {"slug": "audit", "span": 7, "rows": 9}, 3,
        ])  # fmt: skip
        self.assertEqual(self._arrangement(self.user), ["groups", "signups", "audit"])
        self.assertEqual(self._sizes(self.user), {"signups": (4, None)})  # a span or rows that isn't a size is none

    def test_each_person_their_own_sizes(self):
        clerk = _user("clerk", "view_group")
        layouts.resize(self.user, PAGE, "groups", 4, 3, ["signups", "groups"])
        layouts.resize(clerk, PAGE, "groups", 2, 1, ["signups", "groups"])
        self.assertEqual((self._sizes(self.user), self._sizes(clerk)), ({"groups": (4, 3)}, {"groups": (2, 1)}))


class FilterTests(TestCase):
    def test_defaults_are_the_last_7_days_daily_against_the_previous_period(self):
        today = timezone.localdate()
        values = DashboardFilters({}).values
        self.assertEqual(values["start"], (today - dt.timedelta(days=6)).isoformat())
        self.assertEqual(values["end"], today.isoformat())
        self.assertEqual((values["interval"], values["compare"]), ("day", "previous_period"))

    def test_a_range_from_the_date_range_control(self):
        form = DashboardFilters({"start": "2026-10-01", "end": "2026-11-30", "interval": "week", "compare": "none"})
        self.assertEqual(form.values, {"start": "2026-10-01", "end": "2026-11-30", "interval": "week", "compare": "none"})
        window = form.window()
        self.assertFalse(window.compared)
        self.assertEqual(timezone.localtime(window.start).date(), dt.date(2026, 10, 1))
        self.assertEqual(timezone.localtime(window.end).date(), dt.date(2026, 12, 1))

    def test_bad_values_fall_back_and_a_reversed_range_is_turned(self):
        form = DashboardFilters({"start": "2026-11-30", "end": "2026-11-01", "interval": "yearly", "compare": "x"})
        self.assertEqual((form.values["start"], form.values["end"]), ("2026-11-01", "2026-11-30"))
        self.assertEqual((form.values["interval"], form.values["compare"]), ("day", "previous_period"))
        self.assertEqual(DashboardFilters({"start": "nonsense"}).values, DashboardFilters({}).values)

    def test_the_interval_fits_the_range(self):
        self.assertEqual(allowed_intervals(1), ("hour",))
        self.assertEqual(DashboardFilters({"start": "2026-12-01", "end": "2026-12-01", "interval": "day"}).values["interval"], "hour")
        self.assertEqual(allowed_intervals(400), ("week", "month"))
        far = DashboardFilters({"start": "2000-01-01", "end": "2026-12-01"})
        self.assertEqual(far.days, 3 * 366)

    def test_compare_with_the_previous_period_of_the_same_length(self):
        window = periods.window_between(dt.date(2026, 12, 1), dt.date(2026, 12, 7), "day", "previous_period")
        self.assertEqual(window.start - window.compare_start, dt.timedelta(days=7))
        self.assertEqual(len(window.buckets()), 7)

    def test_the_chips_and_the_control(self):
        form = DashboardFilters({"start": "2026-12-01", "end": "2026-12-07"})
        self.assertEqual([chip["name"] for chip in form.chips()], ["interval", "compare"])
        picker = form.picker()
        self.assertEqual((picker.start_name, picker.end_name, picker.submit), ("start", "end", True))
        self.assertEqual(picker.start, dt.date(2026, 12, 1))

    def test_a_pages_own_parameters_are_kept(self):
        register_dashboard_params(PAGE, "station")
        self.addCleanup(register_dashboard_params, PAGE)
        form = DashboardFilters({"start": "2026-12-01", "end": "2026-12-07", "station": "12", "other": "x"}, page=PAGE)
        self.assertEqual(form.extra, {"station": "12"})
        self.assertIn("station=12", form.query(interval="week"))
        self.assertNotIn("station", form.query(station=""))
        self.assertTrue(all("station=12" in option["query"] for chip in form.chips() for option in chip["options"]))
        self.assertNotEqual(form.key(), DashboardFilters({"start": "2026-12-01", "end": "2026-12-07"}, page=PAGE).key())
        self.assertEqual(DashboardFilters({"station": "12"}).extra, {})  # another page's


@override_settings(ROOT_URLCONF=here(".tests.test_dashboard"))
class WidgetViewTests(_Dashboard):
    def setUp(self):
        super().setUp()
        self.client.force_login(_user("boss", is_superuser=True))

    def _url(self, slug, page=PAGE):
        return reverse("admin:ui_dashboard_widget", args=(page, slug))

    def test_a_fragment_for_htmx_a_page_otherwise(self):
        fragment = self.client.get(self._url("signups"), **HTMX)
        self.assertEqual(fragment.status_code, 200)
        self.assertNotContains(fragment, "<html")
        self.assertContains(fragment, "Sign-ups")
        self.assertEqual(fragment["Cache-Control"], "private, max-age=30")
        page = self.client.get(self._url("signups") + "?next=/portal/")
        self.assertContains(page, "<html")
        self.assertContains(page, 'href="/portal/"')

    def test_computed_once_then_kept_and_a_repeat_is_a_304(self):
        first = self.client.get(self._url("signups"), **HTMX)
        again = self.client.get(self._url("signups"), HTTP_IF_NONE_MATCH=first["ETag"], **HTMX)
        self.assertEqual(again.status_code, 304)
        self.assertEqual(CALLS, ["day"])

    def test_the_filters_are_part_of_the_key(self):
        self.client.get(self._url("signups") + "?interval=day", **HTMX)
        self.client.get(self._url("signups") + "?start=2026-10-01&end=2026-11-30&interval=week", **HTMX)
        self.assertEqual(CALLS, ["day", "week"])

    def test_a_version_change_leaves_the_kept_numbers_behind(self):
        version = mock.Mock(return_value=1)
        register_widget("versioned", "Versioned", page=PAGE, compute=_count, version=version)
        try:
            first = self.client.get(self._url("versioned"), **HTMX)
            version.return_value = 2
            second = self.client.get(self._url("versioned"), HTTP_IF_NONE_MATCH=first["ETag"], **HTMX)
            self.assertEqual(second.status_code, 200)
            self.assertEqual(len(CALLS), 2)
        finally:
            unregister_widget(PAGE, "versioned")

    def test_no_data_shows_a_shaded_chart_of_its_kind_under_the_words(self):
        body = self.client.get(self._url("groups"), **HTMX).content.decode()
        empty = body[body.index('<div class="el-wcard-empty">') :]
        shaded = '<div class="el-wcard-empty"><div class="el-chart-ph is-list" aria-hidden="true">'
        self.assertTrue(empty.startswith(shaded))
        self.assertLess(empty.index("el-chart-ph"), empty.index('<span class="el-wcard-pill">No data</span>'))

    def test_a_widget_chooses_its_own_placeholder(self):
        kinds = {kind: register_widget("shaded", "Shaded", page=PAGE, kind=kind, compute=lambda q: None)
                 for kind in ("metric", "chart", "list")}  # fmt: skip
        self.assertEqual({kind: w.placeholder_kind() for kind, w in kinds.items()},
                         {"metric": "metric", "chart": "line", "list": "list"})  # fmt: skip
        register_widget("shaded", "Shaded", page=PAGE, kind="chart", compute=lambda q: None, placeholder="bar")
        try:
            self.assertContains(self.client.get(self._url("shaded"), **HTMX), '<div class="el-chart-ph is-bar"')
            with self.assertRaisesMessage(ValueError, "placeholder must be one of"):
                register_widget("shaded", "Shaded", page=PAGE, compute=lambda q: None, placeholder="pie")
        finally:
            unregister_widget(PAGE, "shaded")

    def test_the_empty_card_says_why_over_its_shaded_chart(self):
        # One card, two reasons: its empty_text reads them from the data; "" keeps "No data"; the words are escaped.
        data = {}
        reasons = {"silent": "Not reported", "early": "Not counted yet", "odd": "<b>Odd</b>", "plain": ""}
        register_widget("reasons", "Reasons", page=PAGE, kind="chart", compute=lambda q: data, filtered=False,
                        empty=lambda found: not found.get("value"), empty_text=lambda found: reasons[found["why"]])  # fmt: skip
        try:
            for why, shown in (("silent", "Not reported"), ("early", "Not counted yet"),
                               ("odd", "&lt;b&gt;Odd&lt;/b&gt;"), ("plain", "No data")):  # fmt: skip
                with self.subTest(why):
                    cache.clear()
                    data.update(why=why)
                    body = self.client.get(self._url("reasons"), **HTMX).content.decode()
                    self.assertIn(f'<span class="el-wcard-pill">{shown}</span>', body)
                    self.assertIn('<div class="el-chart-ph is-line" aria-hidden="true">', body)
            cache.clear()
            data.update(value=3)  # something to show: no words asked for, no placeholder drawn
            with mock.patch.dict(reasons, clear=True):
                body = self.client.get(self._url("reasons"), **HTMX).content.decode()
            self.assertNotIn("el-wcard-pill", body)
            self.assertNotIn("el-chart-ph", body)
        finally:
            unregister_widget(PAGE, "reasons")

    def test_a_long_reason_wraps_centred_clear_of_the_edges_over_the_chart(self):
        css = (Path(__file__).resolve().parent.parent / "static/admin_portal/theme/ui.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.el-wcard-empty>\.el-wcard-pill\{[^}]*max-width:calc\(100% - 16px\)")
        self.assertRegex(css, r"\.el-wcard-empty>\.el-wcard-pill\{[^}]*text-align:center")
        self.assertNotRegex(css, r"\.el-wcard-empty\{[^}]*dashed")  # no dashed box any more

    def test_unknown_is_404_and_forbidden_is_403_before_anything_is_computed(self):
        self.assertEqual(self.client.get(self._url("nope"), **HTMX).status_code, 404)
        self.assertEqual(self.client.get(self._url("signups", page="other"), **HTMX).status_code, 404)
        self.client.force_login(_user("clerk"))
        self.assertEqual(self.client.get(self._url("groups"), **HTMX).status_code, 403)
        self.assertEqual(self.client.post(self._url("signups")).status_code, 405)
        self.assertEqual(CALLS, [])


@override_settings(ROOT_URLCONF=here(".tests.test_dashboard"))
class CatalogueAndLayoutViewTests(_Dashboard):
    def setUp(self):
        super().setUp()
        self.user = _user("clerk", "view_group")
        self.client.force_login(self.user)
        self.layout_url = reverse("admin:ui_dashboard_layout", args=(PAGE,))

    def test_the_catalogue_groups_what_the_person_may_add_and_ticks_what_is_on(self):
        response = self.client.get(reverse("admin:ui_dashboard_catalogue", args=(PAGE,)), **DIALOG)
        self.assertNotContains(response, "<html")
        self.assertContains(response, "data-ui-frame")  # the container's body, 944 px
        self.assertContains(response, 'data-ui-size="lg"')
        self.assertContains(response, "People")
        self.assertNotContains(response, "Security")  # the audit widget needs a permission the clerk hasn't
        self.assertContains(response, 'value="signups" checked')
        self.assertContains(response, 'hx-post="' + self.layout_url)
        page = self.client.get(reverse("admin:ui_dashboard_catalogue", args=(PAGE,)) + "?next=/portal/")
        self.assertContains(page, "<html")
        self.assertNotContains(page, 'hx-post="' + self.layout_url)
        self.assertContains(page, 'name="next" value="/portal/"')

    def test_arrange_keeps_exactly_this_order(self):
        response = self.client.post(self.layout_url, {"mode": "arrange", "widgets": ["groups", "signups"]}, **HTMX)
        self.assertEqual(response.status_code, 204)
        self.assertNotIn("HX-Trigger", response)
        self.assertEqual(DashboardLayout.objects.get(user=self.user, page=PAGE).layout, ["groups", "signups"])

    def test_choose_keeps_places_and_reloads_the_grid(self):
        layouts.save(self.user, PAGE, ["groups", "signups"])
        response = self.client.post(self.layout_url, {"mode": "choose", "widgets": ["signups"]}, **HTMX)
        self.assertIn("ui-dashboard-changed", response["HX-Trigger"])
        self.assertEqual(DashboardLayout.objects.get(user=self.user, page=PAGE).layout, ["signups"])

    def test_apply_in_the_container_closes_it_and_reloads_the_grid(self):
        response = self.client.post(self.layout_url, {"mode": "choose", "widgets": ["signups", "groups"]}, **DIALOG)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(json.loads(response["HX-Trigger"]), {"ui:saved": {"refresh": ["dashboard-grid"]}})
        refused = self.client.post(self.layout_url, {"mode": "choose", "widgets": ["audit", "signups"]}, **DIALOG)
        self.assertEqual(refused.status_code, 422)  # the catalogue again, with the error, the ticks kept
        self.assertContains(refused, "Choose from the charts listed.", status_code=422)
        self.assertContains(refused, 'value="signups" checked', status_code=422)

    def test_without_javascript_back_to_next_on_this_site_only(self):
        ok = self.client.post(self.layout_url, {"mode": "choose", "widgets": ["groups"], "next": "/portal/x/"})
        self.assertRedirects(ok, "/portal/x/", fetch_redirect_response=False)
        evil = self.client.post(self.layout_url, {"mode": "choose", "next": "https://evil.example.com/"})
        self.assertRedirects(evil, reverse("admin:index"), fetch_redirect_response=False)

    def test_a_widget_the_person_may_not_see_or_a_bad_mode_is_refused(self):
        self.assertEqual(self.client.post(self.layout_url, {"mode": "arrange", "widgets": ["audit"]}).status_code, 400)
        self.assertEqual(self.client.post(self.layout_url, {"mode": "sideways"}).status_code, 400)
        self.assertEqual(self.client.get(self.layout_url).status_code, 405)
        other = reverse("admin:ui_dashboard_layout", args=("nope",))
        self.assertEqual(self.client.post(other, {"mode": "arrange"}).status_code, 404)
        self.assertFalse(DashboardLayout.objects.exists())

    def test_resize_keeps_one_cards_size_in_the_persons_own_layout(self):
        boss = _user("boss", is_superuser=True)
        layouts.save(boss, PAGE, ["groups"])
        size = {"mode": "resize", "widget": "groups", "span": "4", "rows": "2"}
        self.assertEqual(self.client.post(self.layout_url, size, **HTMX).status_code, 204)
        self.assertEqual(DashboardLayout.objects.get(user=self.user, page=PAGE).layout,
                         ["signups", {"slug": "groups", "span": 4, "rows": 2}])  # fmt: skip
        self.assertEqual(DashboardLayout.objects.get(user=boss, page=PAGE).layout, ["groups"])  # another's: untouched
        page = self.client.get("/test-dashboard/")
        self.assertContains(page, 'class="el-dash-cell el-span-4 el-rows-2" data-widget="groups"')
        self.assertContains(page, 'class="el-dash-cell el-span-2 el-rows-1" data-widget="signups"')  # the widget's own
        self.assertContains(page, 'data-dash-span="4" data-name="Large" aria-checked="true"')
        self.assertContains(page, 'data-dash-span="3" data-name="Medium" aria-checked="false"')
        self.assertContains(page, 'data-dash-rows="2" data-name="2 rows" aria-checked="true"')
        self.assertContains(page, 'data-dash-rows="1" data-name="1 row" aria-checked="false"')
        back = self.client.post(self.layout_url, {**size, "rows": "3", "next": "/portal/"})
        self.assertRedirects(back, "/portal/", fetch_redirect_response=False)  # without JavaScript
        self.assertEqual(DashboardLayout.objects.get(user=self.user, page=PAGE).layout[1]["rows"], 3)

    def test_resize_refuses_a_card_not_on_the_dashboard_or_a_size_there_is_none_of(self):
        for data in ({"widget": "audit", "span": "4", "rows": "1"},  # not the clerk's to see
                     {"widget": "gone", "span": "4", "rows": "1"}, {"widget": "groups", "span": "5", "rows": "1"},
                     {"widget": "groups", "span": "4", "rows": "4"}, {"widget": "groups", "span": "4"}):  # fmt: skip
            with self.subTest(data):
                response = self.client.post(self.layout_url, {"mode": "resize", **data}, **HTMX)
                self.assertEqual(response.status_code, 400)
        self.assertFalse(DashboardLayout.objects.exists())

    def test_resize_needs_the_csrf_token_and_a_signed_in_person(self):
        size = {"mode": "resize", "widget": "groups", "span": "4", "rows": "2"}
        client = self.client_class(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.layout_url, size).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(self.layout_url, size).status_code, 302)
        self.assertFalse(DashboardLayout.objects.exists())

    def test_a_post_needs_the_csrf_token(self):
        client = self.client_class(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.layout_url, {"mode": "arrange"}).status_code, 403)

    def test_signed_in_staff_only(self):
        self.client.logout()
        self.assertEqual(self.client.post(self.layout_url, {"mode": "arrange"}).status_code, 302)


@override_settings(ROOT_URLCONF=here(".tests.test_dashboard"))
class PageTests(_Dashboard):
    def test_the_page_draws_the_grid_without_computing_a_widget(self):
        self.client.force_login(_user("boss", is_superuser=True))
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get("/test-dashboard/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(CALLS, [])
        self.assertEqual(sum("admin_portal_dashboardlayout" in q["sql"] for q in captured.captured_queries), 1)
        self.assertContains(response, 'x-data="elDashboard"')
        self.assertContains(response, reverse("admin:ui_dashboard_widget", args=(PAGE, "signups")) + "?start=")
        self.assertContains(response, 'data-widget="groups"')
        self.assertNotContains(response, 'data-widget="audit"')  # not on the default arrangement
        self.assertContains(response, "el-span-3")
        self.assertContains(response, 'class="el-drp')  # the date range control

    def test_an_empty_arrangement_offers_add_charts(self):
        user = _user("boss", is_superuser=True)
        layouts.save(user, PAGE, [])
        self.client.force_login(user)
        response = self.client.get("/test-dashboard/")
        self.assertContains(response, "No charts on your overview.")
        main = response.content.decode().split('id="main-content"', 1)[1]  # the page, not the account menu's links
        self.assertEqual(main.count("data-ui-dialog"), 2)  # "+ Add" and "Add charts" open the catalogue

    def test_the_grid_alone_for_the_catalogues_apply(self):
        self.client.force_login(_user("boss", is_superuser=True))
        response = self.client.get("/test-dashboard/", HTTP_HX_TARGET="dashboard-grid", **HTMX)
        body = response.content.decode()
        self.assertTrue(body.lstrip().startswith('<div id="dashboard-grid"'), body[:200])
        self.assertNotIn("el-dash-bar", body)


@override_settings(TIME_ZONE="UTC", FORMAT_MODULE_PATH=here(".ui.formats"), LANGUAGE_CODE="en")
class DateTests(TestCase):
    """Widgets write dates as tables and record pages do (DESIGN_SYSTEM.md §16): day first, a 24-hour clock, the year
    only when it isn't this one."""

    @mock.patch("django.utils.timezone.localdate", return_value=dt.date(2026, 12, 11))
    def test_ui_short_date(self, _today):
        from django.template import Context, Template  # noqa: PLC0415

        template = Template("{% load ui %}{{ when|ui_short_date }}")
        this_year = template.render(Context({"when": dt.datetime(2026, 12, 10, 14, 11, tzinfo=dt.UTC)}))
        self.assertIn(">10 Dec, 14:11</time>", this_year)
        self.assertIn('title="10 Dec 2026, 14:11"', this_year)
        last_year = template.render(Context({"when": dt.datetime(2025, 1, 3, 9, 5, tzinfo=dt.UTC)}))
        self.assertIn(">3 Jan 2025, 09:05</time>", last_year)
        self.assertIn(">10 Dec</time>", template.render(Context({"when": dt.date(2026, 12, 10)})))
