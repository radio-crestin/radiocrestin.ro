"""The account's rows and sections on admin-portal's Settings › Personal details, as Stripe's page (profile_sections.py,
profile_views.py, profile_links.py): who sees what, and that every change still goes through the flow that guards it."""

import re
import time
import unittest

from allauth.mfa.models import Authenticator
from django.apps import apps
from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .. import second_factor
from ..directory import live
from ..profile_links import device_of
from ..templatetags.allauth_ui import second_factor_default
from .helpers import (
    PASSWORD,
    add_passkey_row,
    add_totp,
    confirm_second_factor,
    directory_sign_in_on,
    make_user,
    save_session,
    second_factor_required,
)

PROFILE = "admin:settings_profile"
TRACKED = apps.is_installed("allauth.usersessions")
DIALOG = {"HTTP_X_UI_CONTAINER": "dialog"}


def section(key):
    return f"{reverse(PROFILE)}#section-{key}"


def sections_of(page):
    return re.findall(r'data-profile-section="([^"]+)"', page.content.decode())


def section_html(page, key):
    """One section's markup, from its opening tag to the next section's (or the page's end)."""
    body = page.content.decode()
    start = body.index(f'id="section-{key}"')
    following = body.find('data-profile-section="', body.index('data-profile-section="', start) + 1)
    return body[start : following if following != -1 else len(body)]


def labels(markup):
    return [label.strip() for label in re.findall(r'<dt class="el-pro-label">([^<]+)', markup)]


class ProfileTestCase(TestCase):
    def setUp(self):
        self.user = make_user("ada@example.com")
        add_totp(self.user)
        self.client.force_login(self.user)
        confirm_second_factor(self.client, self.user)

    def page(self):
        return self.client.get(reverse(PROFILE))


class SectionsTests(ProfileTestCase):
    def test_the_accounts_sections_in_stripes_order(self):
        found = sections_of(self.page())
        expected = ["user", "passkeys", "two-step", "language", "sessions"]
        if len(settings.LANGUAGES) < 2:  # radiocrestin.ro, for upstream: no Language section with one language
            expected.remove("language")
        self.assertEqual(found, expected)  # no connected accounts: no provider, no account

    def test_password_and_email_are_rows_of_the_portals_user_section(self):
        page = self.page()
        user = section_html(page, "user")
        self.assertEqual(labels(user), ["Name", "Password", "Email"])  # Stripe's, no separate Sign-in
        self.assertIn("••••••••••", user)
        self.assertIn("ada@example.com", user)
        self.assertIn('data-tip="Changing it signs you out everywhere else."', user)
        self.assertEqual(user.count("data-ui-dialog"), 1)  # one Edit
        self.assertNotIn(reverse("account_change_password"), user)  # in the dialog
        edit = reverse("admin:settings_profile_edit", args=["user"])
        dialog = self.client.get(edit, **DIALOG)
        self.assertContains(dialog, 'name="first_name"')
        self.assertContains(dialog, f'href="{reverse("account_change_password")}"')
        self.assertContains(dialog, "Change password")
        self.assertContains(dialog, f'href="{reverse("account_email")}"')
        self.assertContains(dialog, "Change email")
        self.assertContains(self.client.get(edit), f'href="{reverse("account_email")}"')  # its page without scripts

    @override_settings(**directory_sign_in_on())
    def test_a_directory_account_changes_its_password_in_the_directory(self):
        type(self.user).objects.filter(pk=self.user.pk).update(source="directory")
        session = self.client.session
        session[live.CHECKED_AT] = time.time()  # the directory said "ok" a moment ago
        save_session(self.client, session)
        page = self.page()
        self.assertContains(page, "Your directory&#x27;s password")
        dialog = self.client.get(reverse("admin:settings_profile_edit", args=["user"]), **DIALOG)
        self.assertNotContains(dialog, f'href="{reverse("account_change_password")}"')
        self.assertNotContains(dialog, f'href="{reverse("account_email")}"')

    def test_an_account_without_a_password_sets_one(self):
        self.user.set_unusable_password()
        self.user.save()
        self.client.force_login(self.user)
        confirm_second_factor(self.client, self.user)
        self.assertIn("Not set", section_html(self.page(), "user"))
        dialog = self.client.get(reverse("admin:settings_profile_edit", args=["user"]), **DIALOG)
        self.assertContains(dialog, f'href="{reverse("account_set_password")}"')

    @override_settings(MFA_SUPPORTED_TYPES=["totp", "recovery_codes"])
    def test_passkeys_only_where_allauth_offers_them(self):
        self.assertNotIn("passkeys", sections_of(self.page()))

    def test_staff_who_cant_open_the_admin_have_no_profile(self):
        other = make_user("member@example.com", is_staff=False)
        self.client.force_login(other)
        self.assertEqual(self.page().status_code, 302)  # to the admin's sign-in


@override_settings(SOCIALACCOUNT_PROVIDERS={"google": {"APP": {"client_id": "dummy-id", "secret": "dummy-secret"}}})
class ConnectedAccountsTests(ProfileTestCase):
    PICTURE = "https://lh3.googleusercontent.com/a/ada-photo=s96-c"

    def connect(self, user=None, uid="42", **extra):
        from allauth.socialaccount.models import SocialAccount

        data = {"email": "ada@mail.example", "name": "Ada Lovelace", **extra}
        return SocialAccount.objects.create(user=user or self.user, provider="google", uid=uid, extra_data=data)

    def test_a_configured_provider_not_connected_yet(self):
        page = self.page()
        self.assertIn("connected-accounts", sections_of(page))
        google = section_html(page, "connected-accounts")
        self.assertIn(">Google account</h2>", google)
        self.assertIn("Sign in to", google)
        self.assertIn("using your Google account.", google)
        self.assertIn("Connect Google account", google)
        self.assertIn("process=connect", google)
        self.assertNotIn("el-pro-account", google)

    def test_a_connected_account_as_stripes_section(self):
        account = self.connect(picture=self.PICTURE)
        page = self.page()
        self.assertEqual(sections_of(page)[:2], ["user", "connected-accounts"])  # right after User
        google = section_html(page, "connected-accounts")
        url = reverse("admin:authentication_profile_disconnect", args=[account.pk])
        button = rf'<a href="{url}" class="el-btn el-btn-danger el-btn-sm"[^>]*data-ui-dialog[^>]*>'
        self.assertRegex(google, button + r"(<span[^>]*></span>)?Disconnect Google account</a>")  # filled red
        self.assertIn(f'<img src="{self.PICTURE}" alt="" data-initials="AL" referrerpolicy="no-referrer"', google)
        self.assertIn("<b>Ada Lovelace</b><span>ada@mail.example</span>", google)
        self.assertIn(">AL<img", google)  # the initials under the picture
        images = next(part for part in page["Content-Security-Policy"].split(";") if "img-src" in part)
        self.assertIn("https://lh3.googleusercontent.com", images)  # Personal details only loads it
        self.assertNotIn("lh3.googleusercontent.com", self.client.get(reverse("mfa_index"))["Content-Security-Policy"])

    def test_without_a_picture_the_initials_and_never_a_plain_http_one(self):
        self.connect(picture="http://insecure.example/ada.png")
        google = section_html(self.page(), "connected-accounts")
        self.assertNotIn("<img", google)
        self.assertIn('<span class="el-pro-avatar" aria-hidden="true">AL</span>', google)

    def test_one_section_per_account(self):
        self.connect()
        self.connect(uid="43", email="ada@work.example", name="Ada at work")
        found = sections_of(self.page())
        self.assertIn("connected-accounts", found)
        self.assertIn("connected-accounts-2", found)

    def test_disconnect_goes_through_allauth_and_comes_back(self):
        from allauth.socialaccount.models import SocialAccount

        account = self.connect()
        url = reverse("admin:authentication_profile_disconnect", args=[account.pk])
        dialog = self.client.get(url, **DIALOG)
        self.assertContains(dialog, "Disconnect Google account")
        self.assertContains(dialog, f'action="{reverse("socialaccount_connections")}"')
        self.assertContains(dialog, f'<input type="hidden" name="account" value="{account.pk}">', html=True)
        self.assertContains(self.client.get(url), f'href="{section("connected-accounts")}"')  # its page's Cancel
        response = self.client.post(reverse("socialaccount_connections"), {"account": account.pk})
        self.assertRedirects(self.client.get(response["Location"]), section("connected-accounts"),
                             fetch_redirect_response=False)  # fmt: skip
        self.assertFalse(SocialAccount.objects.filter(pk=account.pk).exists())

    def test_someone_elses_account_is_not_found(self):
        theirs = self.connect(user=make_user("bob@example.com"), uid="7")
        url = reverse("admin:authentication_profile_disconnect", args=[theirs.pk])
        self.assertEqual(self.client.get(url, **DIALOG).status_code, 404)


class PasskeyTests(ProfileTestCase):
    def test_the_section_adds_and_explains_and_the_passkeys_are_two_step_rows(self):
        key = add_passkey_row(self.user, "Laptop")
        page = self.page()
        passkeys = section_html(page, "passkeys")
        self.assertIn(reverse("mfa_add_webauthn"), passkeys)
        self.assertIn("Add passkey", passkeys)
        self.assertIn("can also be used for two-step authentication", passkeys)
        self.assertNotIn("<table", passkeys)  # Stripe's: no table there
        two_step = section_html(page, "two-step")
        self.assertIn("Laptop", two_step)
        self.assertIn(reverse("mfa_edit_webauthn", args=[key.pk]), two_step)
        remove = reverse("admin:authentication_profile_remove_passkey", args=[key.pk])
        self.assertIn(remove, two_step)
        dialog = self.client.get(remove, **DIALOG)
        self.assertContains(dialog, "data-ui-frame")
        self.assertNotContains(dialog, "hx-post")  # it posts as a page: a reauthentication comes back to it
        self.assertContains(dialog, f'action="{reverse("mfa_remove_webauthn", args=[key.pk])}"')
        self.assertContains(dialog, f'<input type="hidden" name="next" value="{section("two-step")}">', html=True)
        self.assertContains(self.client.get(remove), "Remove passkey")  # a page without scripts

    def test_removing_goes_through_allauths_view_and_comes_back(self):
        key = add_passkey_row(self.user, "Laptop")
        response = self.client.post(reverse("mfa_remove_webauthn", args=[key.pk]), {"next": section("two-step")})
        self.assertRedirects(response, section("two-step"), fetch_redirect_response=False)
        self.assertFalse(Authenticator.objects.filter(pk=key.pk).exists())

    def test_removing_asks_who_is_asking_first_then_finishes(self):
        key = add_passkey_row(self.user, "Laptop")
        stale = Client()
        stale.force_login(self.user)  # signed in, but not confirmed lately
        remove = reverse("mfa_remove_webauthn", args=[key.pk])
        response = stale.post(remove, {"next": section("two-step")})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("account_reauthenticate"), response["Location"])
        self.assertTrue(Authenticator.objects.filter(pk=key.pk).exists())
        confirmed = stale.post(response["Location"], {"password": PASSWORD})
        self.assertRedirects(confirmed, section("two-step"), fetch_redirect_response=False)
        self.assertFalse(Authenticator.objects.filter(pk=key.pk).exists())  # the held POST was finished

    @second_factor_required
    def test_the_last_second_factor_of_staff_stays(self):
        Authenticator.objects.filter(user=self.user).delete()
        key = add_passkey_row(self.user, "Only key")
        remove = reverse("admin:authentication_profile_remove_passkey", args=[key.pk])
        self.assertNotContains(self.page(), remove)
        self.assertEqual(self.client.get(remove, **DIALOG).status_code, 404)

    def test_someone_elses_passkey_is_not_found(self):
        other = make_user("bob@example.com")
        key = add_passkey_row(other, "Bob's")
        url = reverse("admin:authentication_profile_remove_passkey", args=[key.pk])
        self.assertEqual(self.client.get(url, **DIALOG).status_code, 404)
        self.assertNotContains(self.page(), "Bob&#x27;s")


class TwoStepTests(ProfileTestCase):
    def test_a_row_per_method_and_per_passkey_or_security_key(self):
        Authenticator.objects.filter(user=self.user, type="totp").update(created_at="2026-01-02T10:00:00Z")
        laptop = add_passkey_row(self.user, "Laptop")
        Authenticator.objects.filter(pk=laptop.pk).update(created_at="2026-03-04T10:00:00Z")
        key = add_passkey_row(self.user, "YubiKey")
        Authenticator.objects.filter(pk=key.pk).update(created_at="2026-02-03T10:00:00Z")
        two_step = section_html(self.page(), "two-step")
        headers = re.findall(r'<th scope="col"[^>]*>(?:<a [^>]*>)?([^<]+)', two_step)
        self.assertEqual(headers[:3], ["Method", "Device", "Date added"])
        self.assertIn('href="?two-step-sort=-added#section-two-step"', two_step)  # Date added sorts
        rows = re.findall(r"<tr>(.*?)</tr>", two_step, re.S)[1:]
        self.assertEqual(len(rows), 3)  # the app and each passkey
        self.assertIn("Authenticator app", rows[0])
        self.assertIn("Default", rows[0])
        self.assertIn("YubiKey", rows[1])  # oldest first
        self.assertIn("Laptop", rows[2])
        self.assertNotIn("Default", rows[1] + rows[2])
        self.assertIn(reverse("mfa_edit_webauthn", args=[key.pk]), rows[1])  # Rename
        self.assertIn(reverse("admin:authentication_profile_default_method", args=["webauthn"]), rows[1])
        self.assertIn(reverse("admin:authentication_profile_remove_passkey", args=[key.pk]), rows[1])
        newest = section_html(self.client.get(reverse(PROFILE), {"two-step-sort": "-added"}), "two-step")
        self.assertLess(newest.index("Laptop"), newest.index("YubiKey"))

    def test_methods_default_and_recovery_codes(self):
        add_passkey_row(self.user, "Laptop")
        page = self.page()
        self.assertContains(page, "Authenticator app")
        self.assertContains(page, "Default")
        self.assertContains(page, "No recovery codes yet")
        self.assertContains(page, reverse("mfa_generate_recovery_codes"))
        make = reverse("admin:authentication_profile_default_method", args=["webauthn"])
        self.assertContains(page, f'action="{make}"')

    def test_make_default_changes_what_the_second_step_offers_first(self):
        add_passkey_row(self.user, "Laptop")
        self.assertEqual(second_factor.default_kind(self.user), "totp")
        url = reverse("admin:authentication_profile_default_method", args=["webauthn"])
        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.client.post(url)
        self.assertRedirects(response, section("two-step"), fetch_redirect_response=False)
        self.assertEqual(second_factor.default_kind(self.user), "webauthn")
        self.assertEqual(second_factor_default(self.user), "webauthn")
        add_passkey_row(self.user, "Phone")  # a new passkey keeps the choice
        self.assertEqual(second_factor.default_kind(self.user), "webauthn")
        Authenticator.objects.filter(user=self.user, type="webauthn").delete()
        self.assertEqual(second_factor.default_kind(self.user), "totp")  # without passkeys, the app again

    def test_a_kind_the_account_hasnt_cant_be_the_default(self):
        url = reverse("admin:authentication_profile_default_method", args=["webauthn"])
        self.assertEqual(self.client.post(url).status_code, 404)
        url = reverse("admin:authentication_profile_default_method", args=["recovery_codes"])
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_add_method_offers_what_the_account_hasnt(self):
        dialog = self.client.get(reverse("admin:authentication_profile_add_method"), **DIALOG)
        self.assertContains(dialog, reverse("mfa_add_webauthn"))
        self.assertNotContains(dialog, reverse("mfa_activate_totp"))  # it has the app
        with self.settings(MFA_SUPPORTED_TYPES=["totp", "recovery_codes"]):
            self.assertEqual(self.client.get(reverse("admin:authentication_profile_add_method")).status_code, 404)

    @second_factor_required
    def test_removing_the_app_needs_another_method(self):
        remove = reverse("admin:authentication_profile_remove_app")
        self.assertEqual(self.client.get(remove, **DIALOG).status_code, 404)  # the only factor of a staff account
        add_passkey_row(self.user, "Laptop")
        dialog = self.client.get(remove, **DIALOG)
        self.assertContains(dialog, f'action="{reverse("mfa_deactivate_totp")}"')


@unittest.skipUnless(TRACKED, "allauth.usersessions is not installed (signed cookie sessions)")
class TrackedSessionsTests(ProfileTestCase):
    def other_session(self):
        other = Client(HTTP_USER_AGENT="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Safari/604")
        other.force_login(self.user)
        other.get(reverse("admin:index"))  # tracked by allauth's middleware
        from allauth.usersessions.models import UserSession

        return other, UserSession.objects.get(session_key=other.session.session_key)

    def test_the_table_and_sign_out_one(self):
        other, session = self.other_session()
        page = self.page()
        self.assertContains(page, "Current session")
        self.assertContains(page, "Safari on iOS")
        self.assertContains(page, "Sign out all other sessions")
        url = reverse("admin:authentication_profile_sign_out_session", args=[session.pk])
        self.assertContains(self.client.get(url, **DIALOG), "data-ui-frame")
        response = self.client.post(url)
        self.assertRedirects(response, section("sessions"), fetch_redirect_response=False)
        self.assertNotIn(SESSION_KEY, other.session)
        self.assertIn(SESSION_KEY, self.client.session)

    def test_sign_out_all_others_through_allauth(self):
        other, _session = self.other_session()
        dialog = self.client.get(reverse("admin:authentication_profile_sign_out_others"), **DIALOG)
        self.assertContains(dialog, f'action="{reverse("usersessions_list")}"')
        response = self.client.post(reverse("usersessions_list"))
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(self.client.get(response["Location"]), section("sessions"), fetch_redirect_response=False)
        self.assertNotIn(SESSION_KEY, other.session)

    def test_this_session_and_someone_elses_are_not_signed_out_here(self):
        from allauth.usersessions.models import UserSession

        self.page()
        mine = UserSession.objects.get(session_key=self.client.session.session_key)
        url = reverse("admin:authentication_profile_sign_out_session", args=[mine.pk])
        self.assertEqual(self.client.post(url).status_code, 404)  # Sign out does that
        bob = make_user("bob@example.com")
        bobs = Client()
        bobs.force_login(bob)
        bobs.get(reverse("account_email"))
        theirs = UserSession.objects.get(user=bob)
        url = reverse("admin:authentication_profile_sign_out_session", args=[theirs.pk])
        self.assertEqual(self.client.post(url).status_code, 404)


@unittest.skipIf(TRACKED, "allauth.usersessions is installed")
class UntrackedSessionsTests(ProfileTestCase):
    @override_settings(SUPERAPP_SESSION_IDLE_SECONDS=3600, SUPERAPP_SESSION_ABSOLUTE_SECONDS=12 * 3600)
    def test_the_limits_and_sign_out(self):
        page = self.page()
        self.assertContains(page, "1 hour")
        self.assertContains(page, "12 hours")
        self.assertContains(page, reverse("account_logout"))

    @override_settings(SUPERAPP_SESSION_IDLE_SECONDS=365 * 24 * 3600, SUPERAPP_SESSION_ABSOLUTE_SECONDS=2 * 24 * 3600)
    def test_long_limits_read_in_years_and_days(self):
        page = self.page()
        self.assertContains(page, "1 year")
        self.assertContains(page, "2 days")
        self.assertNotContains(page, "8760 hours")


class FoldedPagesTests(ProfileTestCase):
    def test_the_overview_pages_go_to_their_section(self):
        pages = (("mfa_index", "two-step"), ("mfa_list_webauthn", "two-step"), ("usersessions_list", "sessions"))
        for name, key in pages:
            with self.subTest(name):
                response = self.client.get(reverse(name))
                self.assertRedirects(response, section(key), fetch_redirect_response=False)

    def test_who_cant_open_the_admin_keeps_the_account_pages(self):
        member = make_user("member@example.com", is_staff=False)
        client = Client()
        client.force_login(member)
        self.assertEqual(client.get(reverse("mfa_index")).status_code, 200)

    def test_a_held_sign_in_keeps_the_setup_page(self):
        session = self.client.session
        session[second_factor.SETUP_SESSION_KEY] = second_factor.SETUP_DONE
        save_session(self.client, session)
        page = self.client.get(reverse("mfa_index"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'id="mfa_continue"')
        self.assertNotContains(page, 'id="profile_back"')

    def test_account_pages_lead_back_and_a_new_password_comes_back(self):
        page = self.client.get(reverse("account_change_password"))
        self.assertContains(page, f'href="{reverse(PROFILE)}" id="profile_back"')
        response = self.client.post(
            reverse("account_change_password"),
            {"oldpassword": PASSWORD, "password1": "a-new-demo-pass-42", "password2": "a-new-demo-pass-42"},
        )
        self.assertRedirects(response, section("user"), fetch_redirect_response=False)

    def test_continue_after_codes_viewed_from_the_profile(self):
        response = self.client.get(reverse("superapp_mfa_continue"))
        self.assertRedirects(response, section("two-step"), fetch_redirect_response=False)


class DeviceTests(TestCase):
    def test_device_names(self):
        chrome = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
        edge = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 Edg/131.0"
        self.assertEqual(device_of(chrome), "Chrome on macOS")
        self.assertEqual(device_of(edge), "Edge on Windows")
        self.assertEqual(device_of(""), "Unknown browser")
