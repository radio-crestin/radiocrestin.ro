"""Account › Sessions under both session setups, and where the user admin shows the password."""

import unittest
from types import SimpleNamespace

from django import forms
from django.apps import apps
from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .helpers import add_totp, confirm_second_factor, make_user

TRACKED = apps.is_installed("allauth.usersessions")


@unittest.skipIf(TRACKED, "allauth.usersessions is installed: allauth's own sessions page answers")
@override_settings(SUPERAPP_SESSION_IDLE_SECONDS=3600, SUPERAPP_SESSION_ABSOLUTE_SECONDS=12 * 3600)
class SessionsNotTrackedTests(TestCase):
    """For accounts without the admin; staff find the same on Personal details (test_profile.py)."""

    def test_the_page_explains_instead_of_a_404(self):
        user = make_user(is_staff=False)
        add_totp(user)
        self.client.force_login(user)
        page = self.client.get(reverse("usersessions_list"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'id="sessions-not-tracked"')
        self.assertContains(page, "no list of the browsers")
        self.assertContains(page, "without activity for 1 hour")
        self.assertContains(page, "ends 12 hours after its sign-in")
        self.assertContains(page, reverse("account_change_password"))
        self.assertIn("no-store", page["Cache-Control"])

    @override_settings(SUPERAPP_SESSION_IDLE_SECONDS=0, SUPERAPP_SESSION_ABSOLUTE_SECONDS=1800)
    def test_limits_that_are_off_are_not_promised(self):
        user = make_user(is_staff=False)
        add_totp(user)
        self.client.force_login(user)
        page = self.client.get(reverse("usersessions_list"))
        self.assertNotContains(page, "without activity")
        self.assertContains(page, "ends 30 minutes after its sign-in")

    def test_signed_out_visitors_go_to_the_sign_in_page(self):
        page = self.client.get(reverse("usersessions_list"))
        self.assertEqual(page.status_code, 302)
        self.assertIn(reverse("account_login"), page["Location"])


class PasswordChangeEndsOtherSessionsTests(TestCase):
    """What the page promises: a new password signs out the other browsers, whatever the session engine."""

    def test_a_new_password_signs_out_another_browser(self):
        user = make_user()
        add_totp(user)
        other = Client()
        other.force_login(user)
        confirm_second_factor(other, user)
        self.assertEqual(other.get(reverse("admin:index")).status_code, 200)
        user.set_password("another-demo-password")
        user.save()
        self.assertEqual(other.get(reverse("admin:index")).status_code, 302)


class SessionListTemplateTests(TestCase):
    """The list of allauth.usersessions, rendered with the context its view passes (any session setup)."""

    def test_each_session_is_a_card_and_the_current_one_is_marked(self):
        now = timezone.now()
        request = RequestFactory().get("/accounts/sessions/")
        request.user = AnonymousUser()
        sessions = [
            SimpleNamespace(
                pk=1, user_agent="Firefox on Linux", ip="192.0.2.10", created_at=now, last_seen_at=now, is_current=True
            ),
            SimpleNamespace(pk=2, user_agent="", ip="198.51.100.7", created_at=now, last_seen_at=now, is_current=False),
        ]
        context = {"sessions": sessions, "session_count": 2, "show_last_seen_at": True, "form": forms.Form()}
        html = render_to_string("usersessions/usersession_list.html", context, request=request)
        self.assertEqual(html.count("data-session="), 2)
        self.assertEqual(html.count("This browser"), 1)
        self.assertIn("192.0.2.10", html)
        self.assertIn("Unknown browser", html)
        self.assertIn("signed in on 2 browsers", html)
        self.assertIn("Sign out the other sessions", html)
        self.assertNotIn("table-xs", html)  # (the old daisyUI table, unstyled under unfold's CSS)


class PasswordFieldPlacementTests(TestCase):
    def test_the_password_sits_in_the_sign_in_section(self):
        root = make_user("root@example.com", is_superuser=True)
        self.client.force_login(root)
        confirm_second_factor(self.client, root)
        target = make_user("target@example.com")
        page = self.client.get(reverse("admin:authentication_user_change", args=[target.pk]))
        self.assertEqual(page.status_code, 200)
        sections = {str(fieldset.name): [line.fields for line in fieldset] for fieldset in page.context["adminform"]}
        first = next(iter(sections.values()))
        self.assertNotIn(["password"], first)
        self.assertIn(["password"], sections["Sign-in"])
