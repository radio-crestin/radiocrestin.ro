import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import RequestDataTooBig
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .. import errors
from .error_urls import SECRET

URLS = "superapp.apps.admin_portal.tests.error_urls"


def _user(name, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    return user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})


class PageAssertions:
    def assertErrorPage(self, response, status, code=None):  # noqa: N802 - unittest style
        self.assertEqual(response.status_code, status)
        body = response.content.decode()
        self.assertIn(f'data-error="{code or status}"', body)
        # the admin's look (the theme's stylesheet, or unfold's without the theme), not Django's plain page
        self.assertTrue("admin_portal/theme/ui.css" in body or "unfold/css/styles.css" in body)
        self.assertIn("--color-base-200", body)  # unfold's colours, merged with the project's
        self.assertIn("arrow_back", body)  # the way back
        self.assertNotIn(SECRET, body)
        self.assertNotIn("Traceback", body)
        return body


@override_settings(ROOT_URLCONF=URLS, DEBUG=False)
class HandlerTests(PageAssertions, TestCase):
    def setUp(self):
        self.client = Client(raise_request_exception=False)

    def test_404(self):
        body = self.assertErrorPage(self.client.get("/errors-test/missing/"), 404)
        self.assertIn(f'href="{reverse("admin:index")}"', body)

    def test_404_does_not_echo_the_path(self):
        response = self.client.get("/no-such-page-marker-91/")
        self.assertErrorPage(response, 404)
        page = response.content.decode().split('id="djDebug"')[0]  # the project's debug toolbar may list it
        self.assertNotIn("marker-91", page)

    def test_500_without_traceback(self):
        self.assertErrorPage(self.client.get("/errors-test/broken/"), 500)

    def test_400(self):
        self.assertErrorPage(self.client.get("/errors-test/suspicious/"), 400)

    def test_403_signed_out_leads_to_sign_in(self):
        body = self.assertErrorPage(self.client.get("/errors-test/forbidden/"), 403)
        self.assertIn("next=%2Ferrors-test%2Fforbidden%2F", body)

    def test_403_signed_in_goes_back(self):
        self.client.force_login(_user("someone"))
        response = self.client.get("/errors-test/forbidden/", HTTP_REFERER="http://testserver/portal/somewhere/")
        body = self.assertErrorPage(response, 403)
        self.assertIn('href="http://testserver/portal/somewhere/"', body)
        self.assertNotIn("next=", body)

    def test_back_link_ignores_other_sites(self):
        response = self.client.get("/errors-test/missing/", HTTP_REFERER="https://evil.example/phish/")
        self.assertNotIn("evil.example", response.content.decode())

    @override_settings(CSRF_FAILURE_VIEW="superapp.apps.admin_portal.errors.csrf_failure")
    def test_csrf_failure(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post("/errors-test/form/", {"x": "1"}, HTTP_REFERER="http://testserver/errors-test/form/")
        body = self.assertErrorPage(response, 403, code="csrf")
        self.assertIn('href="http://testserver/errors-test/form/"', body)
        self.assertNotIn("Reason (shown because DEBUG is on)", body)


class DirectTests(PageAssertions, TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def _request(self, path="/x/", **extra):
        request = self.factory.get(path, **extra)
        request.user = AnonymousUser()
        return request

    def test_csrf_reason_only_with_debug(self):
        with override_settings(DEBUG=True):
            body = errors.csrf_failure(self._request(), reason="CSRF cookie not set.").content.decode()
        self.assertIn("CSRF cookie not set.", body)

    def test_csrf_reload_link_is_never_another_site(self):
        response = errors.csrf_failure(self._request("//evil.example/x/"))
        self.assertNotIn("evil.example", response.content.decode())

    def test_429_page_and_json(self):
        self.assertErrorPage(errors.too_many_requests(self._request()), 429)
        response = errors.too_many_requests(self._request(HTTP_ACCEPT="application/json"))
        self.assertEqual(response.status_code, 429)
        self.assertFalse(json.loads(response.content)["ok"])

    @override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=2621440)  # Django's default; other components raise it
    def test_form_too_big_is_a_413(self):
        response = errors.bad_request(self._request(), RequestDataTooBig("too big"))
        body = self.assertErrorPage(response, 413)
        self.assertIn("2.5", body)  # DATA_UPLOAD_MAX_MEMORY_SIZE, in words

    def test_413_signed_out_leads_to_sign_in(self):
        body = self.assertErrorPage(errors.too_large_answer(self._request(), 0), 413)
        self.assertIn("next=", body)

    def test_413_without_length(self):
        body = errors.too_large_answer(self._request(), None).content.decode()
        self.assertIn("Content-Length", body)

    def test_503_says_when_to_retry(self):
        response = errors.busy_answer(self._request())
        self.assertErrorPage(response, 503)
        self.assertEqual(response["Retry-After"], "5")

    def test_plain_words_when_the_page_cannot_render(self):
        with mock.patch.object(errors.pages, "render_to_string", side_effect=RuntimeError("template broken")):
            with self.assertLogs("superapp.apps.admin_portal.errors", "ERROR"):
                response = errors.server_error(self._request())
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertNotIn("template broken", response.content.decode())

    def test_project_template_can_extend_ours(self):
        """Django's default handler renders the project's 404.html with no context of ours."""
        self.assertIn('data-error="404"', render_to_string("admin_portal/errors/404.html", {"status": 404}))


class WithoutDatabaseTests(PageAssertions, SimpleTestCase):
    """SimpleTestCase refuses every database query: the pages must render without one."""

    def test_every_page_renders_without_the_database(self):
        factory = RequestFactory()

        class BrokenUser:
            @property
            def is_authenticated(self):
                raise RuntimeError("no database")

        def request():
            req = factory.get("/x/")
            req.user = BrokenUser()
            return req

        self.assertErrorPage(errors.server_error(factory.get("/x/")), 500)
        self.assertErrorPage(errors.page_not_found(factory.get("/x/")), 404)
        self.assertErrorPage(errors.bad_request(factory.get("/x/")), 400)
        self.assertErrorPage(errors.permission_denied(factory.get("/x/")), 403)
        self.assertErrorPage(errors.csrf_failure(factory.get("/x/")), 403, code="csrf")
        self.assertErrorPage(errors.too_many_requests(factory.get("/x/")), 429)
        self.assertErrorPage(errors.too_large_answer(factory.get("/x/"), 1024), 413)
        self.assertErrorPage(errors.busy_answer(factory.get("/x/")), 503)
        self.assertErrorPage(errors.permission_denied(request()), 403)
