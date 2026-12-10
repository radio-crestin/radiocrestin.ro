import time

from allauth.mfa.models import Authenticator
from django.test import TestCase, override_settings
from django.urls import reverse

from .helpers import add_passkey_row, add_totp, confirm_second_factor, make_user, mark_reauthenticated, totp_code

CHANGELIST = "admin:authentication_user_changelist"


class StepUpTests(TestCase):
    def setUp(self):
        self.superuser = make_user("root@example.com", is_superuser=True)
        self.secret = add_totp(self.superuser)
        self.member = make_user("member@example.com", is_staff=False)
        add_totp(self.member)
        self.client.force_login(self.superuser)

    def reset(self):
        return self.client.post(
            reverse(CHANGELIST), {"action": "reset_second_factor", "_selected_action": [self.member.pk]}
        )

    def test_dangerous_action_asks_for_the_second_factor_first(self):
        response = self.reset()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("mfa_reauthenticate") + "?next="))
        self.assertTrue(Authenticator.objects.filter(user=self.member).exists())

        # The code on allauth's confirmation page leads back, and the action then runs.
        back = self.client.post(response["Location"], {"code": totp_code(self.secret)})
        self.assertRedirects(back, reverse(CHANGELIST), fetch_redirect_response=False)
        self.reset()
        self.assertFalse(Authenticator.objects.filter(user=self.member).exists())

    def test_a_confirmation_counts_for_a_few_minutes_only(self):
        mark_reauthenticated(self.client, self.superuser, method="mfa", at=time.time() - 301)
        self.assertEqual(self.reset().status_code, 302)
        self.assertTrue(Authenticator.objects.filter(user=self.member).exists())

    def test_a_password_reauthentication_is_not_enough_with_a_second_factor(self):
        mark_reauthenticated(self.client, self.superuser, method="password")
        self.reset()
        self.assertTrue(Authenticator.objects.filter(user=self.member).exists())

    def test_password_page_asks_before_the_form(self):
        url = reverse("admin:auth_user_password_change", args=[self.member.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("next=" + url.replace("/", "%2F"), response["Location"])
        confirm_second_factor(self.client, self.superuser)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_passkey_only_accounts_confirm_with_their_passkey(self):
        Authenticator.objects.filter(user=self.superuser).delete()
        add_passkey_row(self.superuser)
        response = self.reset()
        self.assertTrue(response["Location"].startswith(reverse("mfa_reauthenticate_webauthn")))

    def test_accounts_without_a_second_factor_confirm_with_their_password(self):
        Authenticator.objects.filter(user=self.superuser).delete()
        response = self.reset()
        self.assertTrue(response["Location"].startswith(reverse("account_reauthenticate")))

    @override_settings(SUPERAPP_STEP_UP_SECONDS=0)
    def test_step_up_can_be_turned_off(self):
        self.reset()
        self.assertFalse(Authenticator.objects.filter(user=self.member).exists())
