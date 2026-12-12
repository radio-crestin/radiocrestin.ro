"""The admin theme (ui/model_admin.py): which pages an admin gets, Alpine without eval and its CSP, the icons,
the static files and the shell's defaults."""

import re
from pathlib import Path
from types import SimpleNamespace

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import ReadOnlyPasswordHashField
from django.contrib.auth.models import Group
from django.http import HttpResponse
from django.template import Context, Template
from django.templatetags.static import static
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils.csp import CSP as CSP_SOURCE
from import_export.admin import ImportExportModelAdmin
from unfold.sites import UnfoldAdminSite

from .. import settings as admin_portal_settings
from ..admin import SuperAppModelAdmin
from ..ui import assets, policy, shell
from ..ui.checks import check_theme_middleware
from ..ui.material_icons import MaterialIconsMiddleware, inline_icons

URLS = "superapp.apps.admin_portal.tests.urls"
HTMX = "superapp.apps.admin_portal.ui.htmx.HtmxMiddleware"
ICONS = "superapp.apps.admin_portal.ui.material_icons.MaterialIconsMiddleware"
MESSAGES = "django.contrib.messages.middleware.MessageMiddleware"
CSP = "django.middleware.csp.ContentSecurityPolicyMiddleware"


def _user(name, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    return user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})


def _admin(**attributes):
    """An admin as a project writes it (its class in the project's module, not a library's)."""
    admin_class = type("GroupAdmin", (SuperAppModelAdmin,), {"__module__": "shop.admin", **attributes})
    return admin_class(Group, UnfoldAdminSite(name="policy_test"))


class PolicyTests(SimpleTestCase):
    """Every admin gets the theme's pages unless it set up something they could lose (ui/policy.py)."""

    def test_an_admin_gets_the_theme_by_default(self):
        admin = _admin()
        self.assertTrue(admin.ui_list)
        self.assertTrue(admin.ui_detail)
        self.assertTrue(admin.ui_add_dialog)
        self.assertEqual(admin.change_list_template, "ui/admin/change_list.html")
        self.assertEqual(admin.change_form_template, "ui/admin/detail_form.html")
        self.assertEqual(admin.add_form_template, "ui/admin/add_form.html")

    def test_a_template_of_the_projects_own_keeps_unfolds_page(self):
        admin = _admin(change_list_template="shop/list.html", change_form_template="shop/form.html")
        self.assertFalse(admin.ui_list)
        self.assertFalse(admin.ui_detail)
        # django-import-export draws the project's list template inside its own
        self.assertEqual(admin.ie_base_change_list_template, "shop/list.html")
        self.assertEqual(admin.change_form_template, "shop/form.html")
        self.assertFalse(admin.ui_boost)  # Unfold's list loads fully

    def test_a_librarys_template_does_not_count(self):
        # django-import-export wraps the list template in its own: the theme's list draws its menu itself.
        self.assertTrue(issubclass(SuperAppModelAdmin, ImportExportModelAdmin))
        self.assertTrue(_admin().ui_list)
        self.assertTrue(policy.own(_admin(change_list_template="shop/list.html"), "change_list_template"))
        self.assertFalse(policy.own(_admin(), "change_list_template"))

    def test_sortable_lists_and_horizontal_filters_keep_unfolds_list(self):
        self.assertFalse(_admin(ordering_field="weight").ui_list)
        self.assertFalse(_admin(list_filter_options={"horizontal": True}).ui_list)

    def test_sortable_inlines_and_conditional_fields_keep_unfolds_record_page(self):
        inline = type("Inline", (), {"ordering_field": "weight"})
        self.assertFalse(policy.wants_detail(SimpleNamespace(inlines=[inline], conditional_fields=None)))
        self.assertFalse(_admin(conditional_fields={"name": "true"}).ui_detail)

    def test_an_add_view_of_its_own_keeps_the_add_page(self):
        admin = _admin(add_view=lambda self, request, form_url="", extra_context=None: HttpResponse())
        self.assertFalse(admin.ui_add_dialog)

    def test_an_admin_can_say_no(self):
        admin = _admin(ui_list=False, ui_detail=False, ui_add_dialog=False)
        self.assertFalse(admin.ui_list or admin.ui_detail or admin.ui_add_dialog)

    def test_form_scripts(self):
        class WithScript(forms.TextInput):
            class Media:
                js = ["shop/editor.js"]

        class Plain(forms.Form):
            name = forms.CharField()

        class Scripted(forms.Form):
            name = forms.CharField(widget=WithScript)

        self.assertFalse(policy.form_scripts(Plain()))
        self.assertTrue(policy.form_scripts(Scripted()))


@override_settings(ROOT_URLCONF=URLS)
class ThemePageTests(TestCase):
    """The theme's pages, drawn for a signed-in superuser."""

    def setUp(self):
        self.client.force_login(_user("theme-admin", is_staff=True, is_superuser=True))
        self.group = Group.objects.create(name="Editors")

    def _get(self, name, *args, **headers):
        response = self.client.get(reverse(name, args=args), headers=headers)
        self.assertEqual(response.status_code, 200, response.content[:500])
        return response

    def test_index_uses_the_theme(self):
        body = self._get("admin:index").content.decode()
        self.assertIn("admin_portal/theme/ui.css?v=", body)
        self.assertIn("admin_portal/theme/vendor/alpine.min.js", body)
        self.assertNotIn("unfold/js/alpine/alpine.js", body)

    @override_settings(SECURE_CSP=admin_portal_settings.strict_csp(), SECURE_CSP_REPORT_ONLY={})
    def test_pages_have_no_unsafe_eval(self):
        for name, args in (
            ("admin:index", ()),
            ("theme_test:auth_group_changelist", ()),
            ("theme_test:auth_group_change", (self.group.pk,)),
            ("theme_test:auth_group_add", ()),
        ):
            with self.subTest(name):
                response = self._get(name, *args)
                self.assertNotIn("unsafe-eval", response["Content-Security-Policy"])
                body = response.content.decode()
                # Nothing the policy would block: every inline script has the page's nonce, no inline handlers.
                for tag in re.findall(r"<script\b[^>]*>", body):
                    if "src=" not in tag and "application/json" not in tag:
                        self.assertIn("nonce=", tag)
                self.assertEqual(re.findall(r"\s(on[a-z]+)=[\"']", body), [])

    @override_settings(SECURE_CSP=admin_portal_settings.strict_csp(), SECURE_CSP_REPORT_ONLY={})
    def test_unfolds_own_list_needs_no_eval_either(self):
        response = self._get("eval_test:auth_group_changelist")
        self.assertNotIn("unsafe-eval", response["Content-Security-Policy"])
        body = response.content.decode()
        self.assertNotIn("unfold/js/alpine/alpine.js", body)
        self.assertIn('x-on:input="$el.submit()"', body)  # the horizontal filters, without an inline handler
        self.assertEqual(re.findall(r"\s(on[a-z]+)=[\"']", body), [])

    def test_unfolds_array_widget_renders_our_csp_template(self):
        # The form renderer reads the themes' template_overrides/ too, so unfold.contrib.forms' ArrayWidget gets the
        # copy whose expressions Alpine's CSP build runs (no `new`, no statements).
        from unfold.contrib.forms.widgets import ArrayWidget  # noqa: PLC0415

        html = ArrayWidget().render("tags", ["one", "two"])
        self.assertIn('x-data="unfoldArrayWidget"', html)
        self.assertNotIn("new Date", html)

    def test_unfolds_colour_widget_keeps_its_value_out_of_alpine_expressions(self):
        from unfold.widgets import UnfoldAdminColorInputWidget  # noqa: PLC0415

        html = UnfoldAdminColorInputWidget().render("form-0-accent", "#fff' + x + '")
        self.assertIn('x-data="unfoldColorWidget" data-value="#fff&#x27; + x + &#x27;"', html)
        self.assertNotIn("colorWidget", html.replace("unfoldColorWidget", ""))
        self.assertIn('data-value=""', UnfoldAdminColorInputWidget().render("accent", None))

    def test_list_record_and_add_drawer(self):
        self.assertIn("Editors", self._get("theme_test:auth_group_changelist").content.decode())
        self.assertIn("Editors", self._get("theme_test:auth_group_change", self.group.pk).content.decode())
        drawer = self._get("theme_test:auth_group_add", **{"HX-Request": "true", "X-UI-Container": "drawer"})
        self.assertIn('name="name"', drawer.content.decode())
        self.assertNotIn("<html", drawer.content.decode()[:200].lower())

    def test_adding_in_the_drawer(self):
        response = self.client.post(
            reverse("theme_test:auth_group_add"),
            {"name": "Writers"},
            headers={"HX-Request": "true", "X-UI-Container": "drawer"},
        )
        self.assertEqual(response.status_code, 204)
        self.assertIn("/change/", response["HX-Redirect"])  # the new record's page
        self.assertTrue(Group.objects.filter(name="Writers").exists())

    def test_gallery(self):
        body = self._get("admin:ui_gallery").content.decode()
        self.assertIn("Component gallery", body)


class ReadModeTests(SimpleTestCase):
    """A card in read mode never shows a password's hash or a credential."""

    def _value(self, field, value):
        form = type("F", (forms.Form,), {"secret": field})(initial={"secret": value})
        return str(Template("{% load ui %}{{ form.secret|ui_value }}").render(Context({"form": form})))

    def test_password_hash_and_secrets_are_masked(self):
        hashed = "pbkdf2_sha256$1000000$salt$hash"
        self.assertNotIn("salt$hash", self._value(ReadOnlyPasswordHashField(), hashed))
        self.assertIn("••••••••", self._value(forms.CharField(widget=forms.PasswordInput), "s3cret"))
        self.assertNotIn("s3cret", self._value(forms.CharField(widget=forms.PasswordInput), "s3cret"))
        secret_widget = type("SecretInput", (forms.TextInput,), {})
        self.assertNotIn("token-123", self._value(forms.CharField(widget=secret_widget), "token-123"))
        self.assertEqual(self._value(forms.CharField(), "plain"), "plain")


class IconTests(SimpleTestCase):
    def test_known_names_become_svg(self):
        html = inline_icons('<span class="material-symbols-outlined">search</span>')
        self.assertIn("<svg", html)
        self.assertNotIn(">search<", html)

    def test_unknown_names_stay_for_the_font(self):
        html = '<span class="material-symbols-outlined">no_such_icon_name</span>'
        self.assertEqual(inline_icons(html), html)

    def test_middleware_skips_what_is_not_html(self):
        response = HttpResponse('{"a": "material-symbols-outlined"}', content_type="application/json")
        self.assertIs(MaterialIconsMiddleware(lambda request: response)(RequestFactory().get("/")), response)


class StaticTests(SimpleTestCase):
    def test_theme_files_are_versioned_by_content(self):
        url = assets.versioned("admin_portal/theme/ui.css")
        self.assertRegex(url, r"admin_portal/theme/ui\.css\?v=[0-9a-f]{12}$")
        self.assertEqual(assets.versioned("no/such/file.css"), static("no/such/file.css"))


class ShellTests(SimpleTestCase):
    def test_not_held_unless_an_app_says_so(self):
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(pk=1, is_authenticated=True)
        self.assertFalse(shell.held(request))
        shell.hold(request, True)
        self.assertTrue(shell.held(request))
        self.assertTrue(shell.held(None))

    def test_sidebar_badge(self):
        template = Template("{% load ui %}{% nav_extras item as extras %}{{ extras.badge }}")
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(pk=1, is_authenticated=True)
        for item, badge in (({"badge_callback": "3"}, "3"), ({"badge": "4"}, "4"), ({"badge": lambda r: "5"}, "5")):
            with self.subTest(badge=badge):
                self.assertEqual(template.render(Context({"request": request, "item": item})).strip(), badge)


@override_settings(ROOT_URLCONF=URLS)
class SpeculationTests(SimpleTestCase):
    def test_rules_follow_the_admins_prefix(self):
        rendered = Template("{% load ui %}{% ui_speculation_rules %}").render(Context({}))
        prefix = reverse("admin:index")
        self.assertIn(f'"href_matches": "{prefix}*"', rendered)
        self.assertIn(f'"href_matches": "{prefix}*/export/*"', rendered)


class CheckTests(SimpleTestCase):
    def test_settings_pass(self):
        self.assertEqual(check_theme_middleware(), [])

    def test_missing_or_misplaced_middleware(self):
        with override_settings(MIDDLEWARE=[MESSAGES]):
            self.assertEqual({w.id for w in check_theme_middleware()}, {"admin_portal.W101"})
        with override_settings(MIDDLEWARE=[ICONS, HTMX, MESSAGES]):
            self.assertEqual({w.id for w in check_theme_middleware()}, {"admin_portal.W102"})


def _s3(**options):
    return {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": options}


class SettingsTests(SimpleTestCase):
    """What the theme adds to a project's settings, wherever its app sorts."""

    def _settings(self, **extra):
        main_settings = {
            "BASE_DIR": Path("/app"),
            "TEMPLATES": [{"DIRS": [Path("/app/superapp/templates")], "OPTIONS": {"context_processors": []}}],
            "INSTALLED_APPS": [],
            "MIDDLEWARE": ["django.middleware.security.SecurityMiddleware", MESSAGES],
            **extra,
        }
        admin_portal_settings.extend_superapp_settings(main_settings)
        return main_settings

    def test_middleware_templates_and_csp(self):
        main_settings = self._settings()
        middleware = main_settings["MIDDLEWARE"]
        self.assertEqual(middleware.index(CSP), middleware.index("django.middleware.security.SecurityMiddleware") + 1)
        self.assertGreater(middleware.index(HTMX), middleware.index(MESSAGES))
        self.assertIn(ICONS, middleware)
        self.assertEqual(main_settings["TEMPLATES"][0]["DIRS"], [Path("/app/superapp/templates")])
        loaders = main_settings["TEMPLATES"][0]["OPTIONS"]["loaders"]
        self.assertIn("superapp.apps.admin_portal.themes.loaders.Loader", loaders[0][1])  # tests/test_theme_folders.py
        processors = main_settings["TEMPLATES"][0]["OPTIONS"]["context_processors"]
        self.assertIn("django.template.context_processors.csp", processors)
        self.assertNotIn("unsafe-eval", str(main_settings["SECURE_CSP"]))
        self.assertNotIn("SECURE_CSP_REPORT_ONLY", main_settings)

    def test_static_in_its_location_of_the_media_bucket(self):
        # The default project's layout: the AWS_* settings describe media, static files are in static/ of that bucket.
        policy = self._settings(
            AWS_STORAGE_BUCKET_NAME="assets",
            AWS_S3_ENDPOINT_URL="https://objects.example.com",
            AWS_S3_ADDRESSING_STYLE="path",
            STORAGES={"default": _s3(), "staticfiles": _s3(location="static")},
        )["SECURE_CSP"]
        static, media = "https://objects.example.com/assets/static/", "https://objects.example.com/assets/"
        for directive in ("script-src", "style-src", "font-src"):
            self.assertEqual(policy[directive][-1], static)
            self.assertNotIn(media, policy[directive])
        self.assertEqual(policy["img-src"][-2:], [static, media])
        self.assertNotIn(static, policy["connect-src"])

    def test_static_and_media_in_buckets_of_their_own(self):
        policy = self._settings(
            AWS_STORAGE_BUCKET_NAME="private",
            AWS_S3_ENDPOINT_URL="https://objects.example.com",
            STORAGES={
                "default": _s3(),
                # An option set to None wins over the AWS_* setting, as in django-storages: AWS's endpoint, by region.
                "staticfiles": _s3(
                    bucket_name="public", endpoint_url=None, region_name="eu-central-1", location="static/"
                ),
            },
        )["SECURE_CSP"]
        static, media = "https://s3.eu-central-1.amazonaws.com/public/static/", "https://objects.example.com/private/"
        self.assertEqual(policy["script-src"], [CSP_SOURCE.SELF, CSP_SOURCE.NONCE, static])
        self.assertEqual(policy["img-src"], [CSP_SOURCE.SELF, "data:", static, media])

    def test_a_custom_domain(self):
        policy = self._settings(
            AWS_STORAGE_BUCKET_NAME="private",
            AWS_S3_ADDRESSING_STYLE="virtual",
            STORAGES={"default": _s3(), "staticfiles": _s3(custom_domain="cdn.example.com", location="static")},
        )["SECURE_CSP"]
        self.assertEqual(policy["style-src"][-1], "https://cdn.example.com/static/")
        self.assertEqual(policy["img-src"][-1], "https://private.s3.amazonaws.com/")
        media_cdn = {"STORAGES": {"default": _s3(custom_domain="media.example.com")}}
        self.assertEqual(admin_portal_settings.storage_sources(media_cdn, "default"), ["https://media.example.com/"])

    def test_without_s3_only_the_site(self):
        local = {
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
        }
        # AWS_* settings without an S3 storage serve nothing.
        for extra in ({}, {"STORAGES": local, "AWS_STORAGE_BUCKET_NAME": "assets"}):
            with self.subTest(extra):
                self.assertEqual(self._settings(**extra)["SECURE_CSP"], admin_portal_settings.strict_csp())

    def test_a_projects_policy_wins(self):
        storages = {"default": _s3(bucket_name="media"), "staticfiles": _s3(bucket_name="assets", location="static")}
        main_settings = self._settings(SECURE_CSP={"default-src": ["'self'"]}, STORAGES=storages)
        self.assertEqual(main_settings["SECURE_CSP"], {"default-src": ["'self'"]})
        self.assertNotIn("SECURE_CSP_REPORT_ONLY", main_settings)

    def test_scripts_are_apexcharts_only(self):
        scripts = [script(None) for script in self._settings()["UNFOLD"]["SCRIPTS"]]
        self.assertEqual(len(scripts), 1)
        self.assertTrue(scripts[0].endswith("admin_portal/js/apex.min.js"))
