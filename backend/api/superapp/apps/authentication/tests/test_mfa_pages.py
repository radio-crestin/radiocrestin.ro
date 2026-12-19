"""The second-factor pages: every allauth passkey page comes from this app's templates, and the setup ends with a
"Continue" that goes where the held sign-in was headed when that is a page of this site."""

import re
from pathlib import Path

import allauth
from allauth.mfa.models import Authenticator
from django.conf import settings
from django.shortcuts import resolve_url
from django.template.loader import get_template
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from ..second_factor import NEXT_SESSION_KEY
from .helpers import (
    PASSWORD,
    add_passkey_row,
    add_totp,
    confirm_second_factor,
    make_user,
    save_session,
    second_factor_required,
    totp_code,
)

APP_TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
ALLAUTH_PASSKEY_TEMPLATES = Path(allauth.__file__).resolve().parent / "templates" / "mfa" / "webauthn"
# Pages only: base.html sets the browser title, snippets/ holds allauth's script tags.
PASSKEY_PAGES = sorted(p.name for p in ALLAUTH_PASSKEY_TEMPLATES.glob("*.html") if p.name != "base.html")


def _inline_scripts_without_nonce(body):
    return [
        tag
        for tag in re.findall(r"<script\b[^>]*>", body)
        if "src=" not in tag and "application/json" not in tag and "nonce=" not in tag
    ]


class PasskeyTemplateTests(SimpleTestCase):
    def test_every_allauth_passkey_page_resolves_to_this_app(self):
        self.assertIn("add_form.html", PASSKEY_PAGES)
        self.assertIn("authenticator_list.html", PASSKEY_PAGES)
        for name in PASSKEY_PAGES:
            with self.subTest(name):
                origin = Path(get_template(f"mfa/webauthn/{name}").origin.name).resolve()
                self.assertTrue(origin.is_relative_to(APP_TEMPLATES), f"mfa/webauthn/{name} comes from {origin}")


class PasskeyPageTests(TestCase):
    def setUp(self):
        self.user = make_user()
        add_totp(self.user)
        self.client.force_login(self.user)
        confirm_second_factor(self.client, self.user)

    def test_add_page_in_the_sign_in_layout_started_by_allauths_data_block(self):
        page = self.client.get(reverse("mfa_add_webauthn"))
        self.assertEqual(page.status_code, 200)
        body = page.content.decode()
        self.assertIn('id="page"', body)  # the container component
        self.assertIn('id="mfa_webauthn_add"', body)
        self.assertIn('data-allauth-onload="allauth.webauthn.forms.addForm"', body)
        self.assertIn('<input type="hidden" name="credential"', body)
        self.assertIn("mfa/js/webauthn.js", body)
        self.assertIn("account/js/onload.js", body)
        self.assertEqual(_inline_scripts_without_nonce(body), [])

    def test_list_edit_and_remove_pages(self):
        key = add_passkey_row(self.user, name="Laptop passkey")
        # Staff find their passkeys on Personal details (profile_links.folded); the list is for everyone else.
        listing = self.client.get(reverse("mfa_list_webauthn"))
        self.assertRedirects(
            listing, reverse("admin:settings_profile") + "#section-two-step", fetch_redirect_response=False
        )
        type(self.user).objects.filter(pk=self.user.pk).update(is_staff=False)
        listing = self.client.get(reverse("mfa_list_webauthn"))
        self.assertContains(listing, "Laptop passkey")
        self.assertContains(listing, reverse("mfa_edit_webauthn", kwargs={"pk": key.pk}))
        self.assertContains(listing, reverse("mfa_remove_webauthn", kwargs={"pk": key.pk}))
        self.assertContains(listing, 'id="page"')

        edit_url = reverse("mfa_edit_webauthn", kwargs={"pk": key.pk})
        edit = self.client.get(edit_url)
        self.assertContains(edit, f'action="{edit_url}"')
        renamed = self.client.post(edit_url, {"name": "Work laptop"})
        self.assertRedirects(renamed, reverse("mfa_list_webauthn"), fetch_redirect_response=False)
        key.refresh_from_db()
        self.assertEqual(key.data["name"], "Work laptop")

        remove_url = reverse("mfa_remove_webauthn", kwargs={"pk": key.pk})
        self.assertContains(self.client.get(remove_url), "Work laptop")
        self.client.post(remove_url)
        self.assertFalse(Authenticator.objects.filter(pk=key.pk).exists())  # the authenticator app stays

    def test_confirmation_with_a_passkey(self):
        add_passkey_row(self.user)
        with self.assertLogs("superapp.apps.authentication.passkey_stored", "WARNING"):  # a row without a key
            page = self.client.get(reverse("mfa_reauthenticate_webauthn"))
        self.assertEqual(page.status_code, 200)
        body = page.content.decode()
        self.assertIn('id="mfa_webauthn_reauthenticate"', body)
        self.assertIn('data-allauth-onload="allauth.webauthn.forms.authenticateForm"', body)
        self.assertEqual(_inline_scripts_without_nonce(body), [])


@second_factor_required
class ContinueTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.target = reverse("admin:authentication_user_changelist")

    def sign_in(self, next_url=None):
        data = {"login": self.user.email, "password": PASSWORD}
        if next_url is not None:
            data["next"] = next_url
        return self.client.post(reverse("account_login"), data)

    def activate_totp(self):
        secret = self.client.get(reverse("mfa_activate_totp")).context["form"].secret
        return self.client.post(reverse("mfa_activate_totp"), {"code": totp_code(secret)}, follow=True)

    def test_continue_goes_to_the_sign_ins_next(self):
        self.sign_in(self.target)
        codes = self.activate_totp()
        self.assertEqual(codes.redirect_chain[-1][0], reverse("mfa_view_recovery_codes"))
        body = codes.content.decode()
        continue_url = reverse("superapp_mfa_continue")
        self.assertIn(continue_url, body)
        # Continue first (primary), then Download.
        self.assertLess(body.index(continue_url), body.index(reverse("mfa_download_recovery_codes")))

        response = self.client.get(continue_url)
        self.assertRedirects(response, self.target, fetch_redirect_response=False)
        self.assertNotIn(NEXT_SESSION_KEY, self.client.session)

    def test_a_next_on_another_site_falls_back_to_the_page_after_sign_in(self):
        for unsafe in ("https://evil.example/portal/", "//evil.example/", "javascript:alert(1)"):
            with self.subTest(unsafe):
                self.client.logout()
                Authenticator.objects.filter(user=self.user).delete()
                self.sign_in(unsafe)
                self.assertNotIn(NEXT_SESSION_KEY, self.client.session)
                self.activate_totp()
                response = self.client.get(reverse("superapp_mfa_continue"))
                self.assertRedirects(response, str(settings.LOGIN_REDIRECT_URL), fetch_redirect_response=False)

    def test_an_unsafe_value_in_the_session_is_not_followed(self):
        self.sign_in()
        add_totp(self.user)
        session = self.client.session
        session[NEXT_SESSION_KEY] = "https://evil.example/"
        save_session(self.client, session)
        response = self.client.get(reverse("superapp_mfa_continue"))
        self.assertRedirects(response, str(settings.LOGIN_REDIRECT_URL), fetch_redirect_response=False)

    def test_without_a_next_the_first_page_the_hold_redirected_is_kept(self):
        self.sign_in()
        self.client.get(reverse("admin:index"), headers={"sec-fetch-dest": "image"})  # not a page visit
        self.assertRedirects(self.client.get(self.target), reverse("mfa_index"), fetch_redirect_response=False)
        self.client.get(reverse("admin:index"))  # the first one stays
        add_totp(self.user)
        response = self.client.get(reverse("superapp_mfa_continue"))
        self.assertRedirects(response, self.target, fetch_redirect_response=False)

    def test_continue_without_a_factor_goes_back_to_the_setup(self):
        self.sign_in(self.target)
        response = self.client.get(reverse("superapp_mfa_continue"))
        self.assertRedirects(response, reverse("mfa_index"), fetch_redirect_response=False)
        self.assertEqual(self.client.session[NEXT_SESSION_KEY], self.target)

    def test_setup_page_offers_continue_once_a_factor_exists(self):
        self.sign_in(self.target)
        continue_url = reverse("superapp_mfa_continue")
        self.assertNotContains(self.client.get(reverse("mfa_index")), continue_url)
        add_totp(self.user)
        self.assertContains(self.client.get(reverse("mfa_index")), continue_url)

    def test_after_a_passkey_the_recovery_codes_page_continues_too(self):
        self.sign_in(self.target)
        add_passkey_row(self.user)
        self.client.post(reverse("mfa_generate_recovery_codes"))
        codes = self.client.get(reverse("mfa_view_recovery_codes"))
        self.assertContains(codes, reverse("superapp_mfa_continue"))
        response = self.client.get(reverse("superapp_mfa_continue"))
        self.assertRedirects(response, self.target, fetch_redirect_response=False)

    def test_continue_needs_a_signed_in_user(self):
        response = self.client.get(reverse("superapp_mfa_continue"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(resolve_url(settings.LOGIN_URL)))
