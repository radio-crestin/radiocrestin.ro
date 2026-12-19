import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import strawberry
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase

from superapp.apps.graphql.views import SuperAppGraphQLView

BROWSER_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
SIGNED_IN = type("SignedInUser", (), {"is_authenticated": True, "is_superuser": False})()


@strawberry.type
class Query:
    @strawberry.field
    def hello(self) -> str:
        return "world"


schema = strawberry.Schema(query=Query)


class GraphiQLQueryLinkTests(SimpleTestCase):
    def get(self, path, accept=None, user=SIGNED_IN, **view_options):
        headers = {"HTTP_ACCEPT": accept} if accept is not None else {}
        request = RequestFactory().get(path, **headers)
        request.user = user
        return SuperAppGraphQLView.as_view(schema=schema, **view_options)(request)

    def test_browser_link_with_a_query_opens_graphiql_with_the_query(self):
        response = self.get('/graphql?query={ hello }&variables={"a": 1}', accept=BROWSER_ACCEPT)
        self.assertEqual(response.status_code, 302)
        target = urlsplit(response["Location"])
        self.assertEqual(target.path, "/graphql")
        self.assertEqual(parse_qs(target.query), {"q": ["{ hello }"], "variables": ['{"a": 1}']})

        # Strawberry renders GraphiQL there (this app's page), whose start script reads the query from `q`.
        ide = self.get(response["Location"], accept=BROWSER_ACCEPT)
        self.assertEqual(ide.status_code, 200)
        self.assertIn(b'<script src="/static/graphql/graphiql.js">', ide.content)
        script = (Path(__file__).resolve().parent.parent / "static" / "graphql" / "graphiql.js").read_text()
        self.assertIn("parameters.q", script)

    def test_api_clients_keep_the_json_result(self):
        for accept in ("application/json", "*/*", None, "application/graphql-response+json"):
            with self.subTest(accept=accept):
                response = self.get("/graphql?query={ hello }", accept=accept)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(json.loads(response.content), {"data": {"hello": "world"}})

    def test_anonymous_browsers_keep_the_json_result(self):
        # GraphiQL needs a signed-in session; a public query link keeps answering for anonymous visitors.
        response = self.get("/graphql?query={ hello }", accept=BROWSER_ACCEPT, user=AnonymousUser())
        self.assertEqual(json.loads(response.content), {"data": {"hello": "world"}})

    def test_ide_turned_off_keeps_the_json_result(self):
        response = self.get("/graphql?query={ hello }", accept=BROWSER_ACCEPT, graphql_ide=None)
        self.assertEqual(json.loads(response.content), {"data": {"hello": "world"}})

    def test_browser_without_a_query_gets_graphiql_as_before(self):
        response = self.get("/graphql", accept=BROWSER_ACCEPT)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"graphiql", response.content.lower())
