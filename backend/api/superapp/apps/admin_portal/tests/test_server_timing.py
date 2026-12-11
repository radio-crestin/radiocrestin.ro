from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from ..middleware.server_timing import QueryCounter, ServerTimingMiddleware


class _User:
    is_authenticated = True

    def __init__(self, is_staff, is_superuser=False):
        self.is_staff = is_staff
        self.is_superuser = is_superuser


def _request(user):
    request = RequestFactory().get("/somewhere/")
    request.user = user
    return request


@override_settings(DEBUG=False)
class ServerTimingHeaderTests(SimpleTestCase):
    def _middleware(self):
        return ServerTimingMiddleware(lambda request: HttpResponse("ok"))

    def test_a_superuser_gets_the_header(self):
        response = self._middleware()(_request(_User(is_staff=True, is_superuser=True)))
        self.assertRegex(response["Server-Timing"], r'^db;desc="0 queries";dur=[\d.]+, total;dur=[\d.]+$')

    def test_others_do_not(self):
        self.assertNotIn("Server-Timing", self._middleware()(_request(_User(is_staff=True))))  # a partner may be staff
        self.assertNotIn("Server-Timing", self._middleware()(_request(_User(is_staff=False))))
        self.assertNotIn("Server-Timing", self._middleware()(_request(AnonymousUser())))

    @override_settings(DEBUG=True)
    def test_everyone_gets_it_in_debug(self):
        self.assertIn("Server-Timing", self._middleware()(_request(AnonymousUser())))

    @override_settings(SUPERAPP_SERVER_TIMING_SLOW_MS=0)
    def test_slow_request_is_logged(self):
        with self.assertLogs("superapp.apps.admin_portal.middleware.server_timing", "WARNING") as logs:
            self._middleware()(_request(AnonymousUser()))
        self.assertIn("Slow request: GET '/somewhere/'", logs.output[0])

    @override_settings(SUPERAPP_SERVER_TIMING_SLOW_MS=0)
    def test_slow_log_escapes_newlines_in_the_path(self):
        # %0D%0A is decoded into request.path, as in a real request: it must not start a second log line.
        request = RequestFactory().get("/x%0D%0AWARNING:forged/")
        request.user = AnonymousUser()
        self.assertIn("\n", request.path)
        with self.assertLogs("superapp.apps.admin_portal.middleware.server_timing", "WARNING") as logs:
            self._middleware()(request)
        message = logs.records[0].getMessage()
        self.assertNotIn("\n", message)
        self.assertNotIn("\r", message)
        self.assertIn("'/x\\r\\nWARNING:forged/'", message)

    @override_settings(SUPERAPP_SERVER_TIMING_SLOW_MS=None)
    def test_slow_log_can_be_turned_off(self):
        with self.assertNoLogs("superapp.apps.admin_portal.middleware.server_timing", "WARNING"):
            self._middleware()(_request(AnonymousUser()))

    def test_counter_counts_each_query(self):
        counter = QueryCounter()
        for _ in range(3):
            counter(lambda sql, params, many, context: None, "SELECT 1", None, False, {})
        self.assertEqual(counter.count, 3)


@override_settings(DEBUG=False)
class ServerTimingQueryTests(TestCase):
    def test_counts_the_queries_of_the_request(self):
        def view(request):
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.execute("SELECT 2")
            return HttpResponse("ok")

        response = ServerTimingMiddleware(view)(_request(_User(is_staff=True, is_superuser=True)))
        self.assertIn('db;desc="2 queries"', response["Server-Timing"])
