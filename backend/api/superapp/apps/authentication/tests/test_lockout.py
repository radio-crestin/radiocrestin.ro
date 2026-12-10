from datetime import timedelta
from io import StringIO

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .. import lockout
from ..models import SignInLockout
from .helpers import add_totp, confirm_second_factor, make_user, sign_in, totp_code, wrong_code

LOCKED = "this account is locked"


# allauth's own per-email limit (5 in 5 minutes) would answer before the lock does; it stays on in production.
@override_settings(ACCOUNT_RATE_LIMITS=False, SUPERAPP_LOCKOUT_FAILURES=5, SUPERAPP_LOCKOUT_MINUTES=15)
class LockoutTests(TestCase):
    def setUp(self):
        cache.clear()

    def fail(self, email, times=1, client=None):
        for _ in range(times):
            response = (client or self.client).post(
                reverse("account_login"), {"login": email, "password": "wrong-password"}
            )
        return response

    def test_five_wrong_passwords_lock_the_account(self):
        user = make_user()
        self.assertNotContains(self.fail(user.email, 4), LOCKED)
        self.fail(user.email)
        response = sign_in(self.client, user)  # the right password, refused while locked
        self.assertContains(response, LOCKED)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_an_email_without_an_account_locks_the_same_way(self):
        self.fail("nobody@example.com", 5)
        response = self.fail("nobody@example.com")
        self.assertContains(response, LOCKED)
        row = SignInLockout.objects.get(user__isnull=True)
        self.assertNotIn("nobody", row.key)  # only a hash of the address is stored

    def test_each_lock_in_a_row_doubles_up_to_the_maximum(self):
        self.assertEqual(lockout.lock_period(1), timedelta(minutes=15))
        self.assertEqual(lockout.lock_period(2), timedelta(minutes=30))
        self.assertEqual(lockout.lock_period(3), timedelta(minutes=60))
        with self.settings(SUPERAPP_LOCKOUT_MAX_MINUTES=45):
            self.assertEqual(lockout.lock_period(3), timedelta(minutes=45))

        user = make_user()
        self.fail(user.email, 5)
        first = SignInLockout.objects.get(user=user)
        self.assertEqual(first.locks, 1)
        # The lock ran out and the last failure is older than the counting window.
        long_ago = timezone.now() - timedelta(minutes=20)
        SignInLockout.objects.filter(pk=first.pk).update(locked_until=long_ago, last_failure_at=long_ago)

        self.fail(user.email, 5)
        second = SignInLockout.objects.get(user=user)
        self.assertEqual(second.locks, 2)
        remaining = second.locked_until - timezone.now()
        self.assertGreater(remaining, timedelta(minutes=29))
        self.assertLessEqual(remaining, timedelta(minutes=30))

    @override_settings(SUPERAPP_LOCKOUT_ALERT_AFTER=2)
    def test_repeated_locks_raise_an_alert(self):
        user = make_user()
        alerts = []
        lockout.repeated_lock_alert.connect(lambda **kwargs: alerts.append(kwargs), weak=False, dispatch_uid="t")
        self.addCleanup(lockout.repeated_lock_alert.disconnect, dispatch_uid="t")

        self.fail(user.email, 5)
        self.assertEqual(alerts, [])
        long_ago = timezone.now() - timedelta(minutes=20)
        SignInLockout.objects.filter(user=user).update(locked_until=long_ago, last_failure_at=long_ago)
        with self.assertLogs("superapp.authentication.security", level="ERROR") as logs:
            self.fail(user.email, 5)
        self.assertIn("Repeated sign-in locks", logs.output[0])
        self.assertEqual(alerts[0]["user"], user)
        self.assertEqual(alerts[0]["locks"], 2)

    def test_a_complete_sign_in_clears_the_count(self):
        user = make_user(is_staff=False)
        self.fail(user.email, 4)
        sign_in(self.client, user)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertEqual(SignInLockout.objects.get(user=user).failures, 0)

    def test_wrong_codes_lock_and_the_right_code_is_refused_while_locked(self):
        user = make_user()
        secret = add_totp(user)
        sign_in(self.client, user)
        for _ in range(5):
            self.client.post(reverse("mfa_authenticate"), {"code": wrong_code(secret)})
        self.assertIsNotNone(lockout.locked_until(user))

        response = self.client.post(reverse("mfa_authenticate"), {"code": totp_code(secret)})
        self.assertContains(response, LOCKED)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_admin_unlock_action_and_command(self):
        user = make_user()
        self.fail(user.email, 5)
        admin = make_user("admin@example.com", is_superuser=True)
        add_totp(admin)
        self.client.force_login(admin)
        confirm_second_factor(self.client, admin)
        response = self.client.post(
            reverse("admin:authentication_user_changelist"),
            {"action": "unlock_sign_in", "_selected_action": [user.pk]},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(lockout.locked_until(user))
        self.assertEqual(sign_in(self.client_class(), user).status_code, 302)

        self.fail(user.email, 5)
        out = StringIO()
        call_command("unlock_account", user.email, stdout=out)
        self.assertIn("Unlocked", out.getvalue())
        self.assertIsNone(lockout.locked_until(user))

    @override_settings(SUPERAPP_LOCKOUT_FAILURES=0)
    def test_lockout_can_be_turned_off(self):
        user = make_user(is_staff=False)
        self.fail(user.email, 8)
        response = sign_in(self.client, user)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(SignInLockout.objects.exists())


class LockMessageTests(TestCase):
    def test_lock_message_names_the_minutes_left(self):
        user = make_user()
        SignInLockout.objects.create(
            key=lockout.key_for(user), user=user, locked_until=timezone.now() + timedelta(minutes=5), locks=1
        )
        with self.assertRaisesMessage(Exception, "locked for 5 more minutes"):
            lockout.raise_if_locked(user)
        self.assertIsNone(lockout.locked_until(make_user("other@example.com")))
