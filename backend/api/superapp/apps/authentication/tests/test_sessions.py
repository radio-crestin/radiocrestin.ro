import time

from django.test import TestCase, override_settings
from django.urls import reverse

from ..sessions import ACTIVITY_SESSION_KEY, STARTED_SESSION_KEY
from .helpers import add_totp, make_user, save_session

ADMIN_INDEX = "admin:index"


@override_settings(SUPERAPP_SESSION_IDLE_SECONDS=600, SUPERAPP_SESSION_ABSOLUTE_SECONDS=3600)
class SessionLimitsTests(TestCase):
    def setUp(self):
        self.user = make_user()
        add_totp(self.user)
        self.client.force_login(self.user)

    def shift(self, key, seconds_ago):
        session = self.client.session
        session[key] = int(time.time()) - seconds_ago
        save_session(self.client, session)

    def test_sign_in_starts_both_timers(self):
        session = self.client.session
        self.assertIsInstance(session[STARTED_SESSION_KEY], int)
        self.assertIsInstance(session[ACTIVITY_SESSION_KEY], int)
        self.assertEqual(self.client.get(reverse(ADMIN_INDEX)).status_code, 200)

    def test_idle_session_is_signed_out(self):
        self.shift(ACTIVITY_SESSION_KEY, 601)
        page = self.client.get(reverse(ADMIN_INDEX), follow=True)
        self.assertEqual(page.redirect_chain[-1][0].split("?")[0], reverse("account_login"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(page, "Your session has expired")

    def test_activity_keeps_the_session(self):
        self.shift(ACTIVITY_SESSION_KEY, 500)
        self.assertEqual(self.client.get(reverse(ADMIN_INDEX)).status_code, 200)
        self.assertGreater(self.client.session[ACTIVITY_SESSION_KEY], int(time.time()) - 5)

    def test_session_ends_after_its_absolute_lifetime_however_active(self):
        self.shift(STARTED_SESSION_KEY, 3601)
        response = self.client.get(reverse(ADMIN_INDEX))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_sessions_from_before_count_from_their_next_request(self):
        session = self.client.session
        del session[STARTED_SESSION_KEY]
        del session[ACTIVITY_SESSION_KEY]
        save_session(self.client, session)
        self.assertEqual(self.client.get(reverse(ADMIN_INDEX)).status_code, 200)
        self.assertIsInstance(self.client.session[STARTED_SESSION_KEY], int)

    @override_settings(SUPERAPP_SESSION_IDLE_SECONDS=None, SUPERAPP_SESSION_ABSOLUTE_SECONDS=0)
    def test_limits_can_be_turned_off(self):
        self.shift(ACTIVITY_SESSION_KEY, 10**6)
        self.shift(STARTED_SESSION_KEY, 10**6)
        self.assertEqual(self.client.get(reverse(ADMIN_INDEX)).status_code, 200)
