"""The theme's inputs and helpers (README.md "Your preferences", "Columns", "Structured input", "Diff view", "Site URL",
"Date formats"): the preference and column models, the language middleware, the account menu's save view, the column
chooser, the structured input widget, the diff view, links and the date formats."""

import datetime as dt
import json
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import formats, translation
from unfold.sites import UnfoldAdminSite

from .. import settings as admin_portal_settings
from ..admin import SuperAppModelAdmin
from ..ui import diffs, links, policy
from ..ui.checks import check_site_url, check_theme_middleware
from ..ui.columns import COLUMNS_FIELD, PORTAL_LIST
from ..ui.models import ColumnChoice, UserPreference
from ..ui.preferences import SESSION_KEY
from ..ui.structured_input import StructuredInput

URLS = "superapp.apps.admin_portal.tests.urls"
LANGUAGE = admin_portal_settings.LANGUAGE_PREFERENCE
LOCALE = "django.middleware.locale.LocaleMiddleware"
SESSION = "django.contrib.sessions.middleware.SessionMiddleware"
AUTH = "django.contrib.auth.middleware.AuthenticationMiddleware"
MESSAGES = "django.contrib.messages.middleware.MessageMiddleware"
HTMX = "superapp.apps.admin_portal.ui.htmx.HtmxMiddleware"
ICONS = "superapp.apps.admin_portal.ui.material_icons.MaterialIconsMiddleware"
LANGUAGES = [("en", "English"), ("de", "German")]


def _user(name, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    return user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})


# ---------------------------------------------------------------------------------------------------------- models
class PreferenceModelTests(TestCase):
    def test_blank_means_not_chosen(self):
        preference = UserPreference.objects.create(user=_user("blank"))
        self.assertEqual((preference.theme, preference.density, preference.motion, preference.language), ("",) * 4)
        preference.full_clean()

    @override_settings(LANGUAGES=LANGUAGES)
    def test_values_are_checked(self):
        preference = UserPreference(user=_user("checked"), theme="dark", density="compact", language="de")
        preference.full_clean()
        for field, value in (("theme", "purple"), ("density", "huge"), ("motion", "fast"), ("language", "xx")):
            with self.subTest(field):
                bad = UserPreference(user=preference.user, **{field: value})
                with self.assertRaises(ValidationError):
                    bad.full_clean(exclude=["user"])

    def test_one_row_per_person(self):
        user = _user("once")
        UserPreference.objects.create(user=user)
        with self.assertRaises(IntegrityError), transaction.atomic():
            UserPreference.objects.create(user=user)

    def test_one_column_choice_per_person_and_list(self):
        user = _user("columns")
        ColumnChoice.objects.create(user=user, page="auth.group", hidden=["id"])
        ColumnChoice.objects.create(user=user, page="auth.user")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ColumnChoice.objects.create(user=user, page="auth.group")


# ------------------------------------------------------------------------------------------------------ settings
class LanguageMiddlewareOrderTests(SimpleTestCase):
    """LanguagePreferenceMiddleware goes after LocaleMiddleware and AuthenticationMiddleware, whatever the order."""

    def _insert(self, middleware):
        middleware = list(middleware)
        admin_portal_settings.insert_language_middleware(middleware)
        return middleware

    def test_djangos_own_order(self):
        # Django's default puts the locale before the authentication: the preference needs request.user.
        middleware = self._insert([SESSION, LOCALE, "django.middleware.common.CommonMiddleware", AUTH, MESSAGES])
        self.assertEqual(middleware.index(LANGUAGE), middleware.index(AUTH) + 1)

    def test_right_after_a_later_locale(self):
        middleware = self._insert([SESSION, AUTH, LOCALE, MESSAGES])
        self.assertEqual(middleware.index(LANGUAGE), middleware.index(LOCALE) + 1)

    def test_idempotent_and_moved_into_place(self):
        once = self._insert([SESSION, LOCALE, AUTH])
        self.assertEqual(self._insert(once), once)
        self.assertEqual(self._insert([LANGUAGE, SESSION, LOCALE, AUTH]), once)
        self.assertEqual(once.count(LANGUAGE), 1)

    def test_not_without_locale_middleware(self):
        self.assertNotIn(LANGUAGE, self._insert([SESSION, AUTH]))
        self.assertNotIn(LANGUAGE, self._insert([SESSION, AUTH, LANGUAGE]))


class SettingsTests(SimpleTestCase):
    def _settings(self, **extra):
        app = Path("/app/superapp/apps/admin_portal")
        main_settings = {
            "BASE_DIR": Path("/app"),
            "TEMPLATES": [{"DIRS": [app / "templates"], "OPTIONS": {"context_processors": []}}],
            "INSTALLED_APPS": [],
            "MIDDLEWARE": ["django.middleware.security.SecurityMiddleware", SESSION, LOCALE, AUTH, MESSAGES],
            **extra,
        }
        admin_portal_settings.extend_superapp_settings(main_settings)
        return main_settings

    def test_language_middleware_and_formats(self):
        main_settings = self._settings()
        middleware = main_settings["MIDDLEWARE"]
        # After the locale and the authentication middleware (it reads request.user). The settings groups' time zone
        # middleware also sits right after the authentication middleware, so "directly after" isn't the contract.
        self.assertGreater(middleware.index(LANGUAGE), middleware.index(AUTH))
        self.assertGreater(middleware.index(LANGUAGE), middleware.index(LOCALE))
        self.assertEqual(middleware.count(LANGUAGE), 1)
        self.assertEqual(main_settings["FORMAT_MODULE_PATH"], ["superapp.apps.admin_portal.ui.formats"])

    def test_a_projects_format_module_path_wins(self):
        self.assertEqual(self._settings(FORMAT_MODULE_PATH=["shop.formats"])["FORMAT_MODULE_PATH"], ["shop.formats"])
        self.assertIsNone(self._settings(FORMAT_MODULE_PATH=None)["FORMAT_MODULE_PATH"])  # Django's own formats


class CheckTests(SimpleTestCase):
    def test_settings_pass(self):
        self.assertEqual(check_theme_middleware(), [])
        self.assertEqual(check_site_url(), [])

    def test_language_middleware_missing_or_misplaced(self):
        base = [ICONS, MESSAGES, HTMX]
        with override_settings(MIDDLEWARE=[SESSION, LOCALE, AUTH, *base]):
            self.assertEqual({w.id for w in check_theme_middleware()}, {"admin_portal.W104"})
        with override_settings(MIDDLEWARE=[SESSION, LOCALE, LANGUAGE, AUTH, *base]):
            self.assertEqual({w.id for w in check_theme_middleware()}, {"admin_portal.W105"})
        with override_settings(MIDDLEWARE=[SESSION, LOCALE, AUTH, LANGUAGE, *base]):
            self.assertEqual(check_theme_middleware(), [])
        with override_settings(MIDDLEWARE=[SESSION, AUTH, *base]):  # no locale middleware: nothing to apply
            self.assertEqual(check_theme_middleware(), [])


# ------------------------------------------------------------------------------------------- preferences view
@override_settings(ROOT_URLCONF=URLS, LANGUAGES=LANGUAGES, LANGUAGE_CODE="en")
class PreferencesViewTests(TestCase):
    def setUp(self):
        self.user = _user("prefs", is_staff=True, is_superuser=True)
        self.client.force_login(self.user)
        self.url = reverse("admin:ui_preferences")

    def test_theme_is_saved_and_drawn(self):
        response = self.client.post(self.url, {"theme": "dark", "next": "/portal/"})
        self.assertRedirects(response, "/portal/", fetch_redirect_response=False)
        self.assertEqual(UserPreference.objects.get(user=self.user).theme, "dark")
        body = self.client.get(reverse("admin:index")).content.decode()
        self.assertIn('data-ui-theme="dark"', body)
        self.client.post(self.url, {"theme": "system"})
        self.assertIn('data-ui-theme="auto"', self.client.get(reverse("admin:index")).content.decode())

    def test_language_is_saved_and_applied(self):
        response = self.client.post(self.url, {"language": "de", "next": "/portal/"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "de")
        self.assertEqual(UserPreference.objects.get(user=self.user).language, "de")
        self.assertEqual(self.client.session[SESSION_KEY], "de")
        # The saved language wins over the browser's (LanguagePreferenceMiddleware after LocaleMiddleware).
        self.client.cookies.pop(settings.LANGUAGE_COOKIE_NAME, None)
        page = self.client.get(reverse("admin:index"), headers={"Accept-Language": "en"})
        self.assertEqual(page["Content-Language"], "de")

    def test_bad_values_are_refused(self):
        for data in ({"theme": "purple"}, {"language": "xx"}, {"theme": "dark", "language": "xx"}):
            with self.subTest(data):
                self.assertEqual(self.client.post(self.url, data).status_code, 400)
        self.assertFalse(UserPreference.objects.exclude(theme="", language="").exists())

    def test_next_must_be_this_site(self):
        for target in ("https://evil.example/", "//evil.example/", "javascript:alert(1)"):
            with self.subTest(target):
                response = self.client.post(self.url, {"theme": "light", "next": target})
                self.assertRedirects(response, reverse("admin:index"), fetch_redirect_response=False)

    def test_htmx_gets_no_content(self):
        response = self.client.post(self.url, {"theme": "light"}, headers={"HX-Request": "true"})
        self.assertEqual(response.status_code, 204)
        self.assertEqual(UserPreference.objects.get(user=self.user).theme, "light")

    def test_only_a_signed_in_post(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.client.logout()
        response = self.client.post(self.url, {"theme": "dark"})
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response["Location"])
        self.assertFalse(UserPreference.objects.exists())

    def test_the_account_menu_posts_here(self):
        body = self.client.get(reverse("admin:index")).content.decode()
        self.assertIn(f'hx-post="{self.url}"', body)
        self.assertIn(f'action="{self.url}"', body)  # the language buttons


# ---------------------------------------------------------------------------------------------- column chooser
def _admin(**attributes):
    admin_class = type("GroupAdmin", (SuperAppModelAdmin,), {"__module__": "shop.admin", **attributes})
    return admin_class(Group, UnfoldAdminSite(name="columns_policy_test"))


class ColumnPolicyTests(SimpleTestCase):
    def test_every_list_gets_the_chooser(self):
        self.assertTrue(_admin().ui_columns)
        unfold_list = _admin(ui_list=False)
        self.assertTrue(unfold_list.ui_columns)
        # django-import-export draws its list inside ours
        self.assertEqual(unfold_list.ie_base_change_list_template, PORTAL_LIST)

    def test_a_list_template_of_the_projects_own_is_kept(self):
        admin = _admin(change_list_template="shop/list.html")
        self.assertFalse(admin.ui_columns)
        self.assertEqual(admin.ie_base_change_list_template, "shop/list.html")
        self.assertTrue(_admin(change_list_template="shop/list.html", ui_columns=True).ui_columns)

    def test_off(self):
        self.assertFalse(_admin(ui_columns=False).ui_columns)
        self.assertFalse(policy.form_scripts(forms.Form()))


@override_settings(ROOT_URLCONF=URLS)
class ColumnChooserTests(TestCase):
    def setUp(self):
        self.user = _user("chooser", is_staff=True, is_superuser=True)
        self.client.force_login(self.user)
        Group.objects.create(name="Editors")
        self.url = reverse("columns_test:auth_group_changelist")

    def _headers(self, url=None):
        body = self.client.get(url or self.url).content.decode()
        return body

    def test_default_hidden_columns(self):
        body = self._headers()
        self.assertIn("data-columns", body)
        self.assertIn("column-member_count", body)
        self.assertNotIn("column-permission_count", body)  # hidden until chosen
        self.assertIn('value="permission_count"', body)  # ... and offered in the chooser

    def test_saving_a_choice(self):
        response = self.client.post(self.url, {COLUMNS_FIELD: "1", "columns": ["name", "permission_count"]})
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        choice = ColumnChoice.objects.get(user=self.user, page="auth.group")
        self.assertEqual(choice.hidden, ["id", "member_count"])
        body = self._headers()
        self.assertIn("column-permission_count", body)
        self.assertNotIn("column-member_count", body)
        self.assertNotIn("column-id", body)

    def test_the_first_column_always_stays(self):
        self.client.post(self.url, {COLUMNS_FIELD: "1", "columns": []})
        hidden = ColumnChoice.objects.get(user=self.user).hidden
        self.assertNotIn("name", hidden)
        self.assertIn("column-name", self._headers())

    def test_only_its_own_columns_are_stored(self):
        self.client.post(self.url, {COLUMNS_FIELD: "1", "columns": ["name", "id", "member_count", "password"]})
        self.assertEqual(ColumnChoice.objects.get(user=self.user).hidden, ["permission_count"])

    def test_back_to_the_same_list_only(self):
        query = f"{self.url}?q=Edit"
        response = self.client.post(query, {COLUMNS_FIELD: "1", "columns": ["name"], "next": "https://evil.example/"})
        self.assertRedirects(response, query, fetch_redirect_response=False)

    def test_needs_view_permission(self):
        # On the admin itself: a project's middleware (multi-tenant) may answer such a user before the admin does.
        from django.core.exceptions import PermissionDenied  # noqa: PLC0415
        from django.test import RequestFactory  # noqa: PLC0415

        from .urls import columns_site  # noqa: PLC0415

        admin = columns_site._registry[Group]
        clerk = _user("clerk", is_staff=True)
        request = RequestFactory().post(self.url, {COLUMNS_FIELD: "1", "columns": ["name"]})
        request.user = clerk
        with self.assertRaises(PermissionDenied):
            admin.save_columns(request)
        self.assertFalse(ColumnChoice.objects.exists())
        clerk.user_permissions.add(Permission.objects.get(codename="view_group"))
        request.user = get_user_model().objects.get(pk=clerk.pk)  # fresh permission cache
        self.assertEqual(admin.save_columns(request).status_code, 302)
        self.assertTrue(ColumnChoice.objects.filter(user=clerk).exists())

    def test_not_in_a_popup(self):
        body = self._headers(f"{self.url}?_popup=1")
        self.assertNotIn("data-columns", body)

    def test_per_person(self):
        self.client.post(self.url, {COLUMNS_FIELD: "1", "columns": ["name"]})
        self.client.force_login(_user("other", is_staff=True, is_superuser=True))
        body = self._headers()
        self.assertIn("column-member_count", body)

    def test_on_unfolds_list(self):
        url = reverse("unfold_columns_test:auth_group_changelist")
        body = self._headers(url)
        self.assertIn("data-columns", body)
        self.assertNotIn("column-permission_count", body)
        self.client.post(url, {COLUMNS_FIELD: "1", "columns": ["name", "permission_count"]})
        self.assertIn("column-permission_count", self._headers(url))

    def test_list_editable_columns_stay(self):
        admin = _admin(list_display=("name", "id"), list_editable=("id",), default_hidden_columns=("id",))
        self.assertIn(("id", "ID", True, True), admin.column_choice(self._request()))

    def _request(self):
        from django.test import RequestFactory  # noqa: PLC0415

        request = RequestFactory().get("/")
        request.user = self.user
        return request


# -------------------------------------------------------------------------------------------- structured input
class StructuredInputTests(SimpleTestCase):
    def test_renders_a_textarea_with_its_data_in_an_attribute(self):
        html = StructuredInput(kind="map").render("rules", {"a": "<b>"}, attrs={"id": "id_rules"})
        self.assertIn("<textarea", html)
        self.assertIn('name="rules"', html)
        self.assertNotIn("<script", html)  # htmx drops scripts from swapped HTML; no inline script either
        data = json.loads(html.split('data-structured="', 1)[1].split('"', 1)[0].replace("&quot;", '"'))
        self.assertEqual((data["kind"], data["format"]), ("map", "json"))
        self.assertIn("add", data["texts"])
        self.assertIn("&lt;b&gt;", html)  # the value is escaped in the textarea

    def test_values(self):
        self.assertEqual(StructuredInput(kind="json").format_value({"b": 1}), '{\n  "b": 1\n}')
        self.assertEqual(StructuredInput(kind="json").format_value("{not json"), "{not json")
        self.assertEqual(StructuredInput(kind="list", value_format="lines").format_value(["a", "b"]), "a\nb")
        self.assertEqual(StructuredInput(kind="list", value_format="comma").format_value(["a", "b"]), "a, b")
        self.assertIsNone(StructuredInput(kind="list").format_value(None))

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            StructuredInput(kind="table")
        with self.assertRaises(ValueError):
            StructuredInput(kind="map", value_format="lines")

    def test_no_scripts_of_its_own(self):
        # The editor is in the theme's bundle: a form with it still swaps into an edit card.
        form_class = type("RulesForm", (forms.Form,), {"rules": forms.JSONField(widget=StructuredInput(kind="map"))})
        self.assertFalse(policy.form_scripts(form_class()))


# ------------------------------------------------------------------------------------------------- diff view
class DiffTests(SimpleTestCase):
    def test_contents_stay_text(self):
        view = diffs.build([diffs.Change("<b>x</b>.html", "<script>alert(1)</script>\n", "<img src=x onerror=1>\n")])
        html = render_to_string("ui/components/diff.html", {"view": view})
        self.assertNotIn("<script>alert", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;/script&gt;", html)
        self.assertIn("&lt;", html)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;.html", html)

    def test_lines_words_and_counts(self):
        view = diffs.build([diffs.Change("a.txt", "one\ntwo\nthree\n", "one\nTWO\nthree\nfour\n")])
        (file,) = view.files
        self.assertEqual((file.status, file.added, file.removed), ("changed", 2, 1))
        removed = next(r for r in file.rows if isinstance(r, diffs.Line) and r.kind == "del")
        self.assertIn("<mark>two</mark>", removed.html)
        self.assertEqual(view.summary, "1 file changed")

    def test_far_unchanged_lines_fold(self):
        before = "\n".join(f"line {n}" for n in range(40))
        after = before.replace("line 20", "line twenty")
        (file,) = diffs.build([diffs.Change("long.txt", before, after)]).files
        folds = [r for r in file.rows if isinstance(r, diffs.Fold)]
        self.assertEqual([f.count for f in folds], [17, 16])  # 3 lines of context around the change
        folded = [r for r in file.rows if isinstance(r, diffs.Line) and r.fold is not None]
        self.assertEqual(len(folded), 33)
        html = render_to_string("ui/components/diff.html", {"view": diffs.DiffView([file])})
        self.assertIn("Show 17 hidden lines", html)

    def test_added_removed_unchanged(self):
        view = diffs.build(
            [diffs.Change("new", "", "x\n"), diffs.Change("old", "y\n", ""), diffs.Change("same", "z", "z")]
        )
        self.assertEqual(
            [(f.path, f.status, f.one_sided) for f in view.files], [("new", "added", True), ("old", "removed", True)]
        )
        self.assertEqual(view.summary, "1 file added, 1 file removed")
        self.assertEqual(diffs.build([]).summary, "No differences")

    def test_limits(self):
        huge = "x\n" * (diffs.MAX_FILE_LINES + 1)
        (file,) = diffs.build([diffs.Change("huge.txt", "", huge)]).files
        self.assertTrue(file.too_large)
        self.assertEqual(file.rows, [])
        big = "y" * (diffs.MAX_FILE_BYTES + 1)
        self.assertTrue(diffs.build([diffs.Change("big.bin", "", big)]).files[0].too_large)
        # the page's budget: once spent, further files aren't compared
        chunk = "z\n" * (diffs.MAX_FILE_LINES // 2 - 2)
        entries = [
            diffs.Change(f"f{n}.txt", "", chunk) for n in range(diffs.PAGE_LINE_BUDGET // len(chunk.splitlines()) + 2)
        ]
        view = diffs.build(entries)
        self.assertFalse(view.files[0].too_large)
        self.assertTrue(view.files[-1].too_large)

    def test_word_highlighting_is_bounded(self):
        long_line = "a " * diffs.WORD_DIFF_MAX
        (file,) = diffs.build([diffs.Change("l.txt", long_line + "1", long_line + "2")]).files
        self.assertFalse(any("<mark>" in r.html for r in file.rows if isinstance(r, diffs.Line)))

    def test_fields(self):
        view = diffs.build(
            [
                diffs.Change("plain.txt", "a", "b"),
                diffs.Change(
                    "customer", '{"a": 1, "b": [1]}', '{"a": 2, "c": "<x>"}', kind=diffs.FIELDS, title="Customer"
                ),
            ]
        )
        first = view.files[0]  # values first
        self.assertEqual(first.kind, diffs.FIELDS)
        self.assertEqual([(c.name, c.before, c.after, c.status) for c in first.fields], [
            ("a", "1", "2", "changed"), ("b", "[1]", "—", "removed"), ("c", "—", "<x>", "added"),
        ])  # fmt: skip
        self.assertEqual((first.added, first.removed), (0, 0))  # values, not lines
        self.assertEqual(view.summary, "1 file changed, 3 values changed")
        html = render_to_string("ui/components/diff.html", {"view": view})
        self.assertIn("&lt;x&gt;", html)
        self.assertIn("Customer", html)
        # not JSON objects: the plain diff
        self.assertIsNone(diffs.build([diffs.Change("f", "[1]", "[2]", kind=diffs.FIELDS)]).files[0].fields)

    def test_secrets_show_only_that_they_changed(self):
        view = diffs.build([diffs.Change("api_key", "old-secret", "new-secret", secret=True)])
        html = render_to_string("ui/components/diff.html", {"view": view})
        self.assertNotIn("old-secret", html)
        self.assertNotIn("new-secret", html)
        self.assertEqual(view.files[0].rows, [])

    def test_anchors_are_unique(self):
        view = diffs.build([diffs.Change("a b", "1", "2"), diffs.Change("a-b", "1", "2"), diffs.Change("", "1", "2")])
        self.assertEqual([f.anchor for f in view.files], ["diff-a-b", "diff-a-b-2", "diff-file"])


# ----------------------------------------------------------------------------------------------------- links
class LinkTests(SimpleTestCase):
    @override_settings(SUPERAPP_SITE_URL="https://admin.example.com/")
    def test_web_url(self):
        self.assertEqual(links.site_url(), "https://admin.example.com")
        self.assertEqual(links.web_url("/portal/"), "https://admin.example.com/portal/")
        for path in ("portal/", "//evil.example/", "https://evil.example/"):
            with self.subTest(path), self.assertRaises(ValueError):
                links.web_url(path)

    def test_unset_raises_only_when_used(self):
        with override_settings(SUPERAPP_SITE_URL=""):
            self.assertEqual(check_site_url(), [])
            with self.assertRaisesMessage(ImproperlyConfigured, "SUPERAPP_SITE_URL"):
                links.web_url("/portal/")

    def test_malformed(self):
        for value in ("admin.example.com", "ftp://admin.example.com", "https://admin.example.com/portal", "https://"):
            with self.subTest(value), override_settings(SUPERAPP_SITE_URL=value):
                self.assertEqual([w.id for w in check_site_url()], ["admin_portal.W106"])
                with self.assertRaises(ImproperlyConfigured):
                    links.site_url()


# ------------------------------------------------------------------------------------------------- formats
@override_settings(FORMAT_MODULE_PATH=["superapp.apps.admin_portal.ui.formats"])
class FormatTests(SimpleTestCase):
    def test_german_and_english(self):
        moment = dt.datetime(2026, 10, 15, 11, 21)
        for language, date, both in (
            ("de", "15.10.2026", "15.10.2026, 11:21"),
            ("en", "15 Oct 2026", "15 Oct 2026, 11:21"),
        ):
            with self.subTest(language), translation.override(language):
                formats.reset_format_cache()
                self.assertEqual(formats.date_format(moment.date()), date)
                self.assertEqual(formats.date_format(moment, "DATETIME_FORMAT"), both)
                # input formats stay Django's for the language
                self.assertTrue(formats.get_format("DATE_INPUT_FORMATS"))
        formats.reset_format_cache()
