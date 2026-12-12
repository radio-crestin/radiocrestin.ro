import json
import threading
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.signed_cookies import SessionStore
from django.core.exceptions import ImproperlyConfigured
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from ..checks import body_limit_errors
from ..middleware import body_limit
from ..middleware.body_limit import (
    DEADLINE_KEY,
    FORM,
    KB,
    MB,
    BodyLimitMiddleware,
    parse_limits,
)
from . import error_urls

URLS = "superapp.apps.admin_portal.tests.error_urls"
SMALL = {"anonymous": 1 * KB, "signed_in": 100 * KB, "places": None}


def _user(name, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    return user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})


def _middleware(**limits):
    with override_settings(SUPERAPP_BODY_LIMITS=limits or None):
        return BodyLimitMiddleware(lambda request: HttpResponse("passed"))


def _post(size=0, declared=None, **extra):
    request = RequestFactory().post("/somewhere/", data=b"x" * size, content_type="application/octet-stream", **extra)
    if declared is not None:
        request.META["CONTENT_LENGTH"] = declared
    request.session = SessionStore()  # no account: not signed in
    return request


def _signed_post(account, **extra):
    """A body from a session naming this account (the pools read the session alone)."""
    request = _post(10, **extra)
    request.session[body_limit.SESSION_USER] = account
    return request


class SettingTests(SimpleTestCase):
    def test_on_by_default_with_the_built_in_limits(self):
        with override_settings(SUPERAPP_BODY_LIMITS=None):
            middleware = BodyLimitMiddleware(lambda request: HttpResponse())
        self.assertEqual((middleware.limits.anonymous, middleware.limits.signed_in), (64 * KB, 10 * MB))
        self.assertEqual(middleware.limits.places["readers"], 4)
        self.assertEqual(parse_limits(True), parse_limits(None))  # True (older settings) is the defaults too

    def test_false_is_no_way_to_turn_them_off(self):
        with self.assertRaises(ImproperlyConfigured):
            parse_limits(False)

    def test_an_api_path_takes_its_own_limit_without_a_session(self):
        limits = parse_limits({"api": [(r"/graphql/?", 10 * MB)]})
        self.assertEqual(body_limit.anonymous_limit_of(limits, "/graphql"), 10 * MB)
        self.assertEqual(body_limit.anonymous_limit_of(limits, "/graphql/x"), 64 * KB)  # whole path only
        self.assertEqual(body_limit.anonymous_limit_of(limits, "/accounts/login/"), 64 * KB)
        middleware = _middleware(api=[(r"/somewhere/", 2 * KB)])
        self.assertEqual(middleware(_post(size=2 * KB)).content, b"passed")
        refused = middleware(_post(size=2 * KB + 1))
        self.assertEqual(refused.status_code, 413)
        self.assertNotIn("Sign in", refused.content.decode())  # an API's limit, in bytes, not "sign in first"

    def test_a_dict_changes_only_its_keys(self):
        limits = parse_limits({"signed_in": 5 * MB, "uploads": [(r"/portal/files/upload/", 50 * MB)]})
        self.assertEqual((limits.anonymous, limits.signed_in), (64 * KB, 5 * MB))
        self.assertEqual(body_limit.limit_of(limits, "/portal/files/upload/"), 50 * MB)
        self.assertEqual(body_limit.limit_of(limits, "/portal/files/upload/", "PUT"), 5 * MB)
        self.assertEqual(body_limit.limit_of(limits, "/portal/files/upload/x/"), 5 * MB)  # whole path only

    def test_no_value_means_no_limit(self):
        for bad in ({"signed_in": 0}, {"anonymous": "64"}, {"signed_in": True}, {"surprise": 1}, "yes",
                    {"uploads": [("(", 1)]}, {"api": [("/x/", 0)]}, {"places": {"readers": -1}},
                    {"anonymous_seconds": 0}, False):  # fmt: skip
            with self.subTest(bad=bad), self.assertRaises(ImproperlyConfigured):
                parse_limits(bad)

    def test_system_check(self):
        self.assertEqual(body_limit_errors(None), [])
        self.assertEqual(body_limit_errors(True), [])
        self.assertEqual(body_limit_errors(False)[0].id, "admin_portal.E002")
        self.assertEqual(body_limit_errors({"signed_in": -5})[0].id, "admin_portal.E002")
        self.assertEqual(body_limit_errors({"signed_bytes_per_second": 0})[0].id, "admin_portal.E002")
        self.assertEqual(body_limit_errors({"places": {"account_signed_readers": 0}})[0].id, "admin_portal.E002")


class RefusalTests(SimpleTestCase):
    def test_bodiless_methods_pass(self):
        request = RequestFactory().get("/", HTTP_TRANSFER_ENCODING="chunked")
        self.assertEqual(_middleware()(request).content, b"passed")

    def test_small_anonymous_body_passes(self):
        self.assertEqual(_middleware()(_post(100)).content, b"passed")

    def test_anonymous_over_its_limit_is_413_with_sign_in(self):
        response = _middleware()(_post(declared=str(64 * KB + 1)))
        self.assertEqual(response.status_code, 413)
        self.assertIn("next=", response.content.decode())
        self.assertEqual(response["Content-Length"], str(len(response.content)))

    def test_chunked_is_refused_unread(self):
        response = _middleware()(_post(10, HTTP_TRANSFER_ENCODING="chunked"))
        self.assertEqual(response.status_code, 413)
        self.assertIn("Content-Length", response.content.decode())

    def test_lengths_that_are_no_plain_number(self):
        for declared in ("²", "-1", "+5", "1e9", "5 5", "9" * 4000):
            with self.subTest(declared=declared[:10]):
                self.assertEqual(_middleware()(_post(declared=declared)).status_code, 413)

    def test_json_for_scripts(self):
        response = _middleware()(_post(declared=str(MB), HTTP_ACCEPT="application/json"))
        self.assertEqual(response.status_code, 413)
        self.assertFalse(json.loads(response.content)["ok"])


class PlacesTests(SimpleTestCase):
    def test_busy_when_no_place_is_free(self):
        middleware = _middleware(places={"readers": 1, "address_readers": 1})
        held = middleware.pools.take(_post(10), anonymous=True)
        response = middleware(_post(10))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response["Retry-After"], "5")
        held.give_back()
        self.assertEqual(middleware(_post(10)).content, b"passed")

    def test_a_form_gives_its_places_back_once_read(self):
        seen = []
        middleware = _middleware()
        middleware.get_response = lambda request: seen.append(middleware.pools.bodies.taken) or HttpResponse()
        middleware(_post(100))
        self.assertEqual(seen, [0])  # read whole before the view: its place is free again
        self.assertEqual(middleware.pools.bodies.taken, 0)

    @override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=10)
    def test_an_upload_gives_them_back_when_its_last_byte_is_in(self):
        seen = []
        middleware = _middleware(anonymous=10 * KB)

        def view(request):
            seen.append(middleware.pools.bodies.taken)
            request.read()
            seen.append(middleware.pools.bodies.taken)
            return HttpResponse()

        middleware.get_response = view
        middleware(_post(1000))
        self.assertEqual(seen, [1, 0])

    def test_one_address_can_not_fill_a_pool(self):
        middleware = _middleware()
        first = middleware.pools.take(_post(10), anonymous=True)  # anonymous: 1 per address
        self.assertIsNone(middleware.pools.take(_post(10), anonymous=True))
        other = _post(10, REMOTE_ADDR="10.0.0.9")
        second = middleware.pools.take(other, anonymous=True)
        self.assertIsNotNone(second)
        first.give_back()
        second.give_back()

    def test_one_account_can_not_fill_the_signed_pool(self):
        middleware = _middleware()
        two = [middleware.pools.take(_signed_post("7", REMOTE_ADDR=f"10.0.0.{n}"), anonymous=False) for n in (1, 2)]
        self.assertNotIn(None, two)  # two uploads at once (two tabs) still go
        third = _signed_post("7", REMOTE_ADDR="10.0.0.3")
        self.assertIsNone(middleware.pools.take(third, anonymous=False))
        other = middleware.pools.take(_signed_post("8", REMOTE_ADDR="10.0.0.3"), anonymous=False)
        self.assertIsNotNone(other)  # everyone else still gets in
        for places in (*two, other):
            places.give_back()
        self.assertEqual((middleware.pools.signed.taken, middleware.pools.accounts.by_holder), (0, {}))


class DeadlineTests(SimpleTestCase):
    def test_slow_anonymous_body_gets_a_deadline_that_is_called_off(self):
        sock = mock.Mock()
        request = _post(100)
        request.META["gunicorn.socket"] = sock
        timers = []
        real_timer = threading.Timer

        def timer(*args, **kwargs):
            timers.append(real_timer(*args, **kwargs))
            return timers[-1]

        with mock.patch.object(body_limit.threading, "Timer", side_effect=timer):
            _middleware(anonymous_seconds=7)(request)
        sock.settimeout.assert_called_once_with(7.0)
        self.assertTrue(timers[0].finished.is_set())  # cancelled: the body was in
        self.assertNotIn(DEADLINE_KEY, request.META)

    def test_refusal_closes_the_connection_after_the_answer(self):
        sock = mock.Mock()
        request = _post(declared=str(MB))
        request.META["gunicorn.socket"] = sock
        response = _middleware()(request)
        response.close()
        sock.shutdown.assert_called()


class SignedBodyTests(TestCase):
    def test_a_third_upload_is_told_to_wait_for_the_others(self):
        user = _user("busy")
        self.client.force_login(user)
        middleware = _middleware()
        held = [
            middleware.pools.take(_signed_post(str(user.pk), REMOTE_ADDR=f"10.0.0.{n}"), anonymous=False)
            for n in (1, 2)
        ]
        for accept, words in (("text/html", "Your other upload is still arriving."),
                              ("application/json", "Try again once your other upload has finished.")):  # fmt: skip
            request = _post(10, REMOTE_ADDR="10.0.0.3", HTTP_ACCEPT=accept)
            request.session = self.client.session
            response = middleware(request)
            self.assertEqual(response.status_code, 503)
            self.assertIn(words, response.content.decode())
        for places in held:
            places.give_back()

    def test_a_signed_in_body_gets_a_deadline_by_its_declared_length(self):
        self.client.force_login(_user("slow"))
        request = _post(64 * KB)
        request.session = self.client.session
        sock = mock.Mock()
        request.META["gunicorn.socket"] = sock
        self.assertEqual(_middleware(anonymous_seconds=5)(request).content, b"passed")
        sock.settimeout.assert_called_once_with(7.0)  # 5 seconds, plus 64 KB at 32 KB a second
        self.assertNotIn(DEADLINE_KEY, request.META)


@override_settings(ROOT_URLCONF=URLS, SUPERAPP_BODY_LIMITS=SMALL)
class SignedInTests(TestCase):
    """Through the project's MIDDLEWARE (settings.py puts the middleware after the session)."""

    def setUp(self):
        self.client.force_login(_user("uploader"))

    def test_middleware_sits_after_the_session_and_before_csrf(self):
        from django.conf import settings

        middleware = settings.MIDDLEWARE
        ours = middleware.index("superapp.apps.admin_portal.middleware.body_limit.BodyLimitMiddleware")
        self.assertGreater(ours, middleware.index("django.contrib.sessions.middleware.SessionMiddleware"))
        self.assertLess(ours, middleware.index("django.middleware.csrf.CsrfViewMiddleware"))

    def test_signed_in_takes_more_than_anonymous(self):
        upload = SimpleUploadedFile("a.bin", b"x" * (50 * KB))
        response = self.client.post("/errors-test/echo/", {"file": upload})
        self.assertEqual(response.status_code, 200)
        self.assertIn(f"files {50 * KB}", response.content.decode())

    def test_multipart_over_the_limit_is_413(self):
        upload = SimpleUploadedFile("a.bin", b"x" * (100 * KB + FORM + 1))
        response = self.client.post("/errors-test/echo/", {"file": upload})
        self.assertEqual(response.status_code, 413)
        self.assertIn("100", response.content.decode())  # how much the page takes

    @override_settings(SUPERAPP_BODY_LIMITS={**SMALL, "uploads": [(r"/errors-test/upload/echo/", MB)]})
    def test_an_upload_page_takes_its_own_limit(self):
        upload = SimpleUploadedFile("a.bin", b"x" * (500 * KB))
        self.assertEqual(self.client.post("/errors-test/upload/echo/", {"file": upload}).status_code, 200)
        upload = SimpleUploadedFile("a.bin", b"x" * (500 * KB))
        self.assertEqual(self.client.post("/errors-test/echo/", {"file": upload}).status_code, 413)

    def test_anonymous_gets_its_own_limit(self):
        self.client.logout()
        upload = SimpleUploadedFile("a.bin", b"x" * (50 * KB))
        response = self.client.post("/errors-test/echo/", {"file": upload})
        self.assertEqual(response.status_code, 413)
        self.assertIn("Sign in", response.content.decode())

    @override_settings(
        FILE_UPLOAD_MAX_MEMORY_SIZE=1,
        FILE_UPLOAD_HANDLERS=["superapp.apps.admin_portal.middleware.body_limit.SpoolingHandler"],
    )
    def test_spooled_files_are_removed_when_the_request_ends(self):
        error_urls.SPOOLED.clear()
        upload = SimpleUploadedFile("a.bin", b"x" * (20 * KB))
        self.assertEqual(self.client.post("/errors-test/echo/", {"file": upload}).status_code, 200)
        self.assertEqual(len(error_urls.SPOOLED), 1)
        self.assertTrue(error_urls.SPOOLED[0].closed)
