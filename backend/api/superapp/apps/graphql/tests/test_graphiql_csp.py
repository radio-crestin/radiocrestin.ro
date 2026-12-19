import re

import strawberry
from django.middleware.csp import ContentSecurityPolicyMiddleware
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.utils.csp import CSP

from superapp.apps.graphql import settings as graphql_settings
from superapp.apps.graphql import vendor
from superapp.apps.graphql.views import SuperAppGraphQLView

STRICT = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],
}
SIGNED_IN = type("SignedInUser", (), {"is_authenticated": True, "is_superuser": False})()


@strawberry.type
class Query:
    @strawberry.field
    def hello(self) -> str:
        return "world"


schema = strawberry.Schema(query=Query)


class GraphiQLPageTests(SimpleTestCase):
    @override_settings(SECURE_CSP=STRICT, SECURE_CSP_REPORT_ONLY={})
    def test_graphiql_loads_everything_from_the_site_under_the_projects_policy(self):
        view = SuperAppGraphQLView.as_view(schema=schema)
        request = RequestFactory().get("/graphql", HTTP_ACCEPT="text/html")
        request.user = SIGNED_IN
        response = ContentSecurityPolicyMiddleware(lambda request: view(request))(request)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('id="graphiql"', html)
        scripts = re.findall(r"<script\b[^>]*>", html)
        self.assertEqual(
            [re.search(r'src="([^"]+)"', tag).group(1) for tag in scripts],
            [
                "/static/graphql/vendor/graphiql/react.production.min.js",
                "/static/graphql/vendor/graphiql/react-dom.production.min.js",
                "/static/graphql/vendor/graphiql/graphiql.min.js",
                "/static/graphql/vendor/graphiql/plugin-explorer.umd.js",
                "/static/graphql/graphiql.js",
            ],
        )  # no inline script, nothing from another host
        self.assertNotRegex(html, r"""(?:src|href)=["']?(?:https?:)?//""")
        header = response["Content-Security-Policy"]
        self.assertNotIn("unpkg", header)  # the project's policy, unchanged
        self.assertNotIn("http", header)

    def test_every_vendored_file_has_its_recorded_bytes(self):
        self.assertEqual(vendor.check(vendor.load()), [])
        self.assertEqual({entry["package"] for entry in vendor.load()["files"]},
                         {"react", "react-dom", "graphiql", "@graphiql/plugin-explorer"})  # fmt: skip


class ApiBodyLimitTests(SimpleTestCase):
    def test_api_key_requests_to_graphql_take_its_upload_limit(self):
        main_settings = {"DATA_UPLOAD_MAX_MEMORY_SIZE": 10}
        graphql_settings._allow_api_bodies(main_settings, r"/graphql", 10)
        self.assertEqual(main_settings["SUPERAPP_BODY_LIMITS"], {"api": [(r"/graphql", 10)]})

    def test_a_projects_own_limits_keep_their_keys(self):
        main_settings = {"SUPERAPP_BODY_LIMITS": {"signed_in": 5, "api": [(r"/api/.*", 7)]}}
        graphql_settings._allow_api_bodies(main_settings, r"/graphql", 10)
        graphql_settings._allow_api_bodies(main_settings, r"/graphql", 10)  # once only
        self.assertEqual(
            main_settings["SUPERAPP_BODY_LIMITS"], {"signed_in": 5, "api": [(r"/api/.*", 7), (r"/graphql", 10)]}
        )


class DebugToolbarHookTests(SimpleTestCase):
    def test_strawberry_djangos_toolbar_hook_is_a_static_script(self):
        # Rendered by its DebugToolbarMiddleware without a request, so it can't carry a nonce: a file from the site.
        html = render_to_string("strawberry_django/debug_toolbar.html")
        self.assertEqual(re.findall(r"<script\b[^>]*>", html), ['<script src="/static/graphql/debug_toolbar.js">'])
