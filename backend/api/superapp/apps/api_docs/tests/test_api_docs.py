import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils.translation import gettext_lazy

from .. import checks as api_checks
from .. import documents
from .. import settings as app_settings
from ..documents import SCALAR_DEFAULTS, DocumentError, all_documents, make, scalar_config

HERE = Path(__file__).resolve().parent
APP = HERE.parent
JSON_FILE = HERE / "openapi.json"
YAML_FILE = HERE / "openapi.yaml"


def build_plain():
    return {"openapi": "3.1.0", "info": {"title": gettext_lazy("Plain"), "version": "1"}, "paths": {}}


def build_for(request):
    return {"openapi": "3.1.0", "info": {"title": f"For {request.user}", "version": "1"}, "paths": {}}


def build_yaml():
    return "openapi: 3.1.0\ninfo:\n  title: Text\n  version: '1'\npaths: {}\n"


DOCUMENTS = [
    {"slug": "json-file", "title": "JSON file", "file": str(JSON_FILE)},
    {"slug": "yaml-file", "title": "YAML file", "file": str(YAML_FILE)},
    {"slug": "plain", "title": "Plain", "callable": "superapp.apps.api_docs.tests.test_api_docs.build_plain"},
    {"slug": "for-request", "title": "For request", "callable": build_for},
    {"slug": "yaml-text", "title": "YAML text", "callable": build_yaml},
    {"slug": "elsewhere", "title": "Elsewhere", "url": "/api/openapi.json"},
    {"slug": "named", "title": "Named", "url_name": "admin:index"},
]


def no_app_hooks():
    """Only the setting's documents (the test package's own api_docs.py is found only by HookTests)."""
    return mock.patch.object(documents, "hook_apps", return_value=[])


def _user(name, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    return user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})


class DocumentDeclarationTests(SimpleTestCase):
    def test_exactly_one_source(self):
        with self.assertRaisesMessage(DocumentError, "needs exactly one of"):
            make({"slug": "a", "title": "A"}, "here")
        with self.assertRaisesMessage(DocumentError, "needs exactly one of"):
            make({"slug": "a", "url": "/x", "file": "x.json"}, "here")

    def test_slug_and_keys_and_file_type(self):
        with self.assertRaisesMessage(DocumentError, "letters, digits"):
            make({"slug": "a b", "url": "/x"}, "here")
        with self.assertRaisesMessage(DocumentError, "unknown keys ['path']"):
            make({"slug": "a", "url": "/x", "path": "y"}, "here")
        with self.assertRaisesMessage(DocumentError, "must end in .json, .yaml or .yml"):
            make({"slug": "a", "file": "schema.txt"}, "here")
        with self.assertRaisesMessage(DocumentError, "is a dict"):
            make("v1", "here")

    def test_title_defaults_to_slug_and_relative_files_start_at_base_dir(self):
        document = make({"slug": "v1", "file": "docs/openapi.yaml"}, "here")
        self.assertEqual(document.title, "v1")
        from django.conf import settings

        self.assertEqual(document.path(), Path(settings.BASE_DIR) / "docs/openapi.yaml")
        self.assertEqual(document.content_type(), "application/yaml")

    @override_settings(SUPERAPP_API_DOCS_DOCUMENTS=[{"slug": "a", "url": "/x"}, {"slug": "a", "url": "/y"}])
    def test_a_slug_used_twice_is_refused(self):
        with no_app_hooks(), self.assertRaisesMessage(DocumentError, "Two API documents use the slug 'a'"):
            all_documents()

    def test_callable_with_or_without_request(self):
        request = SimpleNamespace(user="ann")
        self.assertEqual(make({"slug": "a", "callable": build_for}, "x").build(request)["info"]["title"], "For ann")
        self.assertEqual(make({"slug": "a", "callable": build_plain}, "x").build(request)["openapi"], "3.1.0")


class HookTests(SimpleTestCase):
    def test_apps_add_documents_from_their_api_docs_module(self):
        from .. import tests as package

        app = SimpleNamespace(name="superapp.apps.api_docs.tests", module=package)
        with (
            override_settings(SUPERAPP_API_DOCS_DOCUMENTS=[{"slug": "setting", "url": "/x"}]),
            mock.patch.object(documents, "hook_apps", return_value=[app]),
        ):
            found = all_documents()
        self.assertEqual([d.slug for d in found], ["setting", "from-app"])
        self.assertEqual(found[1].origin, "superapp.apps.api_docs.tests.api_docs.api_docs_documents()")
        self.assertEqual(found[1].build(None)["info"]["title"], "From an app")


class SystemCheckTests(SimpleTestCase):
    def run_check(self):
        with no_app_hooks():
            return api_checks.api_documents()

    @override_settings(SUPERAPP_API_DOCS_DOCUMENTS=[{"slug": "v1"}])
    def test_wrong_document_is_an_error(self):
        self.assertEqual([m.id for m in self.run_check()], ["api_docs.E001"])

    @override_settings(SUPERAPP_API_DOCS_DOCUMENTS=[{"slug": "v1", "file": "/nowhere/openapi.json"}])
    def test_missing_file_is_a_warning(self):
        self.assertEqual([m.id for m in self.run_check()], ["api_docs.W001"])

    @override_settings(SUPERAPP_API_DOCS_DOCUMENTS=DOCUMENTS, SUPERAPP_API_DOCS_SCALAR={"sources": []})
    def test_scalar_options_the_page_sets_are_refused(self):
        self.assertEqual([m.id for m in self.run_check()], ["api_docs.E002"])

    @override_settings(SUPERAPP_API_DOCS_DOCUMENTS=DOCUMENTS)
    def test_valid_configuration_passes(self):
        self.assertEqual(self.run_check(), [])


class ScalarConfigTests(SimpleTestCase):
    def test_read_only_and_air_gapped_by_default(self):
        config = scalar_config()
        self.assertTrue(config["hideTestRequestButton"])
        self.assertTrue(config["hideClientButton"])
        self.assertEqual(config["documentDownloadType"], "none")
        self.assertFalse(config["telemetry"])
        self.assertFalse(config["withDefaultFonts"])
        self.assertEqual(config["agent"], {"disabled": True})
        self.assertEqual(config["mcp"], {"disabled": True})
        self.assertEqual(config["showDeveloperTools"], "never")

    @override_settings(SUPERAPP_API_DOCS_SCALAR={"hideTestRequestButton": False})
    def test_project_options_are_merged_over_the_defaults(self):
        config = scalar_config()
        self.assertFalse(config["hideTestRequestButton"])
        self.assertTrue(config["hideClientButton"])
        self.assertTrue(SCALAR_DEFAULTS["hideTestRequestButton"])


class NothingFromElsewhereTests(SimpleTestCase):
    def test_the_vendored_script_has_its_recorded_bytes(self):
        from superapp.apps.api_docs import vendor  # noqa: PLC0415

        self.assertEqual(vendor.check(vendor.load()), [])
        entry = vendor.load()["files"][0]
        self.assertEqual(
            (entry["package"], entry["version"], entry["license"]), ("@scalar/api-reference", "1.83.0", "MIT")
        )

    def test_bundle_has_no_cdn_fonts_and_no_source_map(self):
        bundle = (APP / "static/api_docs/vendor/scalar/standalone.js").read_text()
        self.assertNotIn("fonts.scalar.com", bundle)
        self.assertNotIn("sourceMappingURL", bundle)
        self.assertIn("createApiReference", bundle)

    def test_page_loads_nothing_from_another_host(self):
        template = (APP / "templates/api_docs/page.html").read_text()
        self.assertEqual(re.findall(r"(?:src|href)=\"(?:https?:)?//", template), [])
        self.assertNotIn("<script>", template)  # no inline script: only data blocks and static files


class SidebarTests(SimpleTestCase):
    def _settings(self, **project):
        return {"INSTALLED_APPS": [], "UNFOLD": {"SIDEBAR": {"navigation": []}}, **project}

    def _items(self, main_settings):
        return [
            (group.get("key"), item["link"])
            for group in main_settings["UNFOLD"]["SIDEBAR"]["navigation"]
            for item in group["items"]
        ]

    def test_item_in_the_administration_group(self):
        main_settings = self._settings()
        app_settings.extend_superapp_settings(main_settings)
        self.assertEqual(main_settings["INSTALLED_APPS"], ["superapp.apps.api_docs"])
        self.assertEqual(self._items(main_settings), [("administration", reverse("admin:api_docs"))])
        group = main_settings["UNFOLD"]["SIDEBAR"]["navigation"][0]
        self.assertEqual((str(group["title"]), group["order"]), ("Administration", 900))

    def test_project_picks_the_group_or_none(self):
        main_settings = self._settings(SUPERAPP_API_DOCS_SIDEBAR_GROUP="developers")
        app_settings.extend_superapp_settings(main_settings)
        self.assertEqual(self._items(main_settings), [("developers", reverse("admin:api_docs"))])
        main_settings = self._settings(SUPERAPP_API_DOCS_SIDEBAR_GROUP=None)
        app_settings.extend_superapp_settings(main_settings)
        self.assertEqual(self._items(main_settings), [])


@override_settings(SUPERAPP_API_DOCS_DOCUMENTS=DOCUMENTS)
class PageTests(TestCase):
    def setUp(self):
        self.hooks = no_app_hooks()
        self.hooks.start()
        self.addCleanup(self.hooks.stop)
        self.page = reverse("admin:api_docs")

    def _staff(self, *permissions):
        user = _user("staff", is_staff=True)
        for codename in permissions:
            user.user_permissions.add(Permission.objects.get(codename=codename))
        return user

    def test_signed_out_goes_to_sign_in(self):
        response = self.client.get(self.page)
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response["Location"])

    def test_staff_without_the_permission_is_refused(self):
        self.client.force_login(self._staff())
        self.assertEqual(self.client.get(self.page).status_code, 403)
        url = reverse("admin:api_docs_document", args=["json-file"])
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_staff_with_the_permission_sees_every_document(self):
        self.client.force_login(self._staff("view_api_docs"))
        response = self.client.get(self.page)
        self.assertEqual(response.status_code, 200)
        self.assertIn("private", response["Cache-Control"])
        self.assertIn("no-store", response["Cache-Control"])
        sources = response.context["sources"]
        self.assertEqual([s["slug"] for s in sources], [d["slug"] for d in DOCUMENTS])
        urls = {s["slug"]: s["url"] for s in sources}
        self.assertEqual(urls["elsewhere"], "/api/openapi.json")
        self.assertEqual(urls["named"], reverse("admin:index"))
        self.assertEqual(urls["plain"], reverse("admin:api_docs_document", args=["plain"]))
        self.assertContains(response, 'id="api-docs-sources"')
        self.assertContains(response, 'id="api-docs-config"')
        self.assertContains(response, "api_docs/vendor/scalar/standalone.js")
        self.assertContains(response, 'id="api-docs-reference"')

    @override_settings(SUPERAPP_API_DOCS_PERMISSION=None)
    def test_permission_none_lets_every_staff_user_in(self):
        self.client.force_login(self._staff())
        self.assertEqual(self.client.get(self.page).status_code, 200)

    def test_non_staff_is_refused_even_with_the_permission(self):
        user = _user("member")
        user.user_permissions.add(Permission.objects.get(codename="view_api_docs"))
        self.client.force_login(user)
        self.assertNotEqual(self.client.get(self.page).status_code, 200)

    @override_settings(SUPERAPP_API_DOCS_DOCUMENTS=[])
    def test_without_documents_the_page_says_how_to_add_one(self):
        self.client.force_login(_user("root", is_staff=True, is_superuser=True))
        response = self.client.get(self.page)
        self.assertContains(response, "data-api-docs-empty")
        self.assertNotContains(response, "standalone.js")

    @override_settings(SUPERAPP_API_DOCS_DOCUMENTS=[{"slug": "broken", "url_name": "no-such-url"}, DOCUMENTS[0]])
    def test_a_url_name_that_does_not_reverse_leaves_the_others(self):
        self.client.force_login(_user("root", is_staff=True, is_superuser=True))
        with self.assertLogs("superapp.apps.api_docs.views", "ERROR"):
            response = self.client.get(self.page)
        self.assertEqual([s["slug"] for s in response.context["sources"]], ["json-file"])
        self.assertEqual(response.context["failed"], ["broken"])

    def test_scripts_carry_the_csp_nonce(self):
        middleware = ["django.middleware.csp.ContentSecurityPolicyMiddleware"]
        from django.conf import settings
        from django.utils.csp import CSP

        with override_settings(
            MIDDLEWARE=[*settings.MIDDLEWARE, *middleware],
            SECURE_CSP={"default-src": [CSP.SELF], "script-src": [CSP.SELF, CSP.NONCE]},
        ):
            self.client.force_login(_user("root", is_staff=True, is_superuser=True))
            response = self.client.get(self.page)
        nonce = re.search(r"'nonce-([^']+)'", response["Content-Security-Policy"]).group(1)
        self.assertContains(response, f'standalone.js" defer nonce="{nonce}"')
        self.assertContains(response, f'docs.js" defer nonce="{nonce}"')


@override_settings(SUPERAPP_API_DOCS_DOCUMENTS=DOCUMENTS)
class DocumentEndpointTests(TestCase):
    def setUp(self):
        self.hooks = no_app_hooks()
        self.hooks.start()
        self.addCleanup(self.hooks.stop)
        self.user = _user("root", is_staff=True, is_superuser=True)
        self.client.force_login(self.user)

    def get(self, slug):
        return self.client.get(reverse("admin:api_docs_document", args=[slug]))

    def test_json_file(self):
        response = self.get("json-file")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json; charset=utf-8")
        self.assertIn("private", response["Cache-Control"])
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(json.loads(response.content)["info"]["title"], "Demo API")

    def test_yaml_file_is_passed_as_it_is(self):
        response = self.get("yaml-file")
        self.assertEqual(response["Content-Type"], "application/yaml; charset=utf-8")
        self.assertEqual(response.content, YAML_FILE.read_bytes())

    def test_callables(self):
        self.assertEqual(json.loads(self.get("plain").content)["info"]["title"], "Plain")
        self.assertEqual(json.loads(self.get("for-request").content)["info"]["title"], f"For {self.user}")
        response = self.get("yaml-text")
        self.assertEqual(response["Content-Type"], "application/yaml; charset=utf-8")
        self.assertIn(b"title: Text", response.content)

    def test_url_documents_and_unknown_slugs_are_not_served_here(self):
        self.assertEqual(self.get("elsewhere").status_code, 404)
        self.assertEqual(self.get("nothing").status_code, 404)

    @override_settings(SUPERAPP_API_DOCS_DOCUMENTS=[{"slug": "gone", "file": "/nowhere/openapi.json"}])
    def test_missing_file_is_not_found(self):
        with self.assertLogs("superapp.apps.api_docs.views", "ERROR"):
            self.assertEqual(self.get("gone").status_code, 404)

    def test_signed_out_is_sent_to_sign_in(self):
        self.client.logout()
        self.assertEqual(self.get("json-file").status_code, 302)


class PermissionRuleTests(SimpleTestCase):
    def test_may_view_rules(self):
        from ..permissions import may_view

        self.assertFalse(may_view(None))
        anonymous = SimpleNamespace(is_authenticated=False, is_active=True)
        self.assertFalse(may_view(anonymous))
        inactive = SimpleNamespace(is_authenticated=True, is_active=False, is_superuser=True)
        self.assertFalse(may_view(inactive))
        superuser = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=True)
        self.assertTrue(may_view(superuser))
