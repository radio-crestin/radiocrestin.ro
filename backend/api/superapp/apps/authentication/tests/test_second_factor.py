from allauth.mfa.adapter import get_adapter as get_mfa_adapter
from allauth.mfa.models import Authenticator
from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from ..second_factor import SETUP_SESSION_KEY
from .helpers import (
    add_passkey_row,
    add_totp,
    make_user,
    mark_reauthenticated,
    second_factor_required,
    sign_in,
    totp_code,
    wrong_code,
)

ADMIN_INDEX = "admin:index"


class SecondFactorSettingsTests(TestCase):
    def test_mfa_installed_with_totp_passkeys_and_recovery_codes(self):
        self.assertIn("allauth.mfa", settings.INSTALLED_APPS)
        self.assertEqual(settings.MFA_ADAPTER, "superapp.apps.authentication.adapters.SuperAppMFAAdapter")
        self.assertEqual(set(settings.MFA_SUPPORTED_TYPES), {"totp", "webauthn", "recovery_codes"})


@second_factor_required
class SetupHoldTests(TestCase):
    def test_staff_without_factor_is_held_on_the_setup_after_signing_in(self):
        user = make_user()
        response = sign_in(self.client, user)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.client.session[SETUP_SESSION_KEY])

        response = self.client.get(reverse(ADMIN_INDEX))
        self.assertRedirects(response, reverse("mfa_index"), fetch_redirect_response=False)
        page = self.client.get(reverse("mfa_index"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "set up an authenticator app or a passkey")
        # A held session can't post to other pages either.
        self.assertEqual(self.client.post(reverse("admin:authentication_user_changelist"), {}).status_code, 403)

    def test_first_factor_right_after_sign_in_needs_no_second_password(self):
        sign_in(self.client, make_user())
        response = self.client.get(reverse("mfa_activate_totp"))
        self.assertEqual(response.status_code, 200)

    def test_hold_ends_once_a_factor_exists(self):
        user = make_user()
        sign_in(self.client, user)
        add_totp(user)
        response = self.client.get(reverse(ADMIN_INDEX))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.session[SETUP_SESSION_KEY], "done")

    def test_recovery_codes_after_the_first_factor_need_no_second_password(self):
        user = make_user()
        sign_in(self.client, user)
        secret = self.client.get(reverse("mfa_activate_totp")).context["form"].secret
        response = self.client.post(reverse("mfa_activate_totp"), {"code": totp_code(secret)}, follow=True)
        self.assertEqual(response.redirect_chain[-1][0], reverse("mfa_view_recovery_codes"))
        self.assertContains(response, "Unused codes")

    def test_sign_out_stays_open_while_held(self):
        sign_in(self.client, make_user())
        self.assertEqual(self.client.get(reverse("account_logout")).status_code, 200)

    def test_non_staff_users_are_not_held(self):
        user = make_user("member@example.com", is_staff=False)
        sign_in(self.client, user)
        self.assertNotIn(SETUP_SESSION_KEY, self.client.session)

    def test_sessions_not_made_by_allauth_are_not_held(self):
        """Existing sessions, force_login in tests and a project's own login() keep working."""
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(reverse(ADMIN_INDEX)).status_code, 200)


class SignInWithTotpTests(TestCase):
    def test_password_then_code(self):
        user = make_user()
        secret = add_totp(user)
        response = sign_in(self.client, user)
        self.assertRedirects(response, reverse("mfa_authenticate"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

        response = self.client.post(reverse("mfa_authenticate"), {"code": wrong_code(secret)})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

        response = self.client.post(reverse("mfa_authenticate"), {"code": totp_code(secret)})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertEqual(self.client.get(reverse(ADMIN_INDEX)).status_code, 200)


@second_factor_required
class LastFactorTests(TestCase):
    def test_staff_cannot_remove_their_last_factor(self):
        user = make_user()
        add_totp(user)
        totp = Authenticator.objects.get(user=user, type=Authenticator.Type.TOTP)
        adapter = get_mfa_adapter()
        self.assertFalse(adapter.can_delete_authenticator(totp))

        passkey = add_passkey_row(user)
        self.assertTrue(adapter.can_delete_authenticator(totp))
        self.assertTrue(adapter.can_delete_authenticator(passkey))

    def test_users_without_the_requirement_can_remove_it(self):
        user = make_user("member@example.com", is_staff=False)
        add_totp(user)
        totp = Authenticator.objects.get(user=user, type=Authenticator.Type.TOTP)
        self.assertTrue(get_mfa_adapter().can_delete_authenticator(totp))

    def test_last_passkey_is_not_removed(self):
        user = make_user()
        passkey = add_passkey_row(user)
        self.client.force_login(user)
        mark_reauthenticated(self.client, user)
        response = self.client.post(reverse("mfa_remove_webauthn", args=[passkey.pk]))
        self.assertRedirects(response, reverse("mfa_list_webauthn"), fetch_redirect_response=False)
        self.assertTrue(Authenticator.objects.filter(pk=passkey.pk).exists())


@override_settings(SUPERAPP_SECOND_FACTOR_REQUIRED=False)
class OptionalSecondFactorTests(TestCase):
    """A project that sets SUPERAPP_SECOND_FACTOR_REQUIRED = False: the second factor is each account's choice."""

    def test_staff_without_factor_are_not_held(self):
        sign_in(self.client, make_user())
        self.assertNotIn(SETUP_SESSION_KEY, self.client.session)
        self.assertEqual(self.client.get(reverse(ADMIN_INDEX)).status_code, 200)

    def test_staff_can_remove_their_last_factor(self):
        user = make_user()
        add_totp(user)
        totp = Authenticator.objects.get(user=user, type=Authenticator.Type.TOTP)
        self.assertTrue(get_mfa_adapter().can_delete_authenticator(totp))

    def test_staff_with_a_factor_are_still_asked_for_it(self):
        user = make_user()
        add_totp(user)
        response = sign_in(self.client, user)
        self.assertRedirects(response, reverse("mfa_authenticate"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)
