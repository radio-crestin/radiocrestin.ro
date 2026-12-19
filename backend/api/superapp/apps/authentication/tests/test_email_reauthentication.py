"""Changing the account's email addresses asks for the password (or the second factor) again: allauth's
ACCOUNT_REAUTHENTICATION_REQUIRED, on by default in settings.py, unless the session confirmed it in the last 5
minutes."""

import time

from allauth.account.models import EmailAddress
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from ..settings import extend_superapp_settings
from .helpers import make_user, mark_reauthenticated

REQUIRED = "ACCOUNT_REAUTHENTICATION_REQUIRED"


def project_settings(**own):
    found = {"INSTALLED_APPS": [], "MIDDLEWARE": [], **own}
    extend_superapp_settings(found)
    return found


class SettingTests(SimpleTestCase):
    def test_on_unless_the_project_turns_it_off(self):
        self.assertIs(project_settings()[REQUIRED], True)
        self.assertIs(project_settings(**{REQUIRED: False})[REQUIRED], False)


class EmailChangeTests(TestCase):
    def setUp(self):
        self.user = make_user("ada@example.com", is_staff=False)
        EmailAddress.objects.create(user=self.user, email="ada@example.com", primary=True, verified=True)
        EmailAddress.objects.create(user=self.user, email="ada@work.example.com", primary=False, verified=True)
        self.client.force_login(self.user)  # signed in, nothing confirmed since

    def post(self, data):
        return self.client.post(reverse("account_email"), data)

    def assert_asks_again(self, page):
        self.assertEqual(page.status_code, 302)
        self.assertTrue(page["Location"].startswith(reverse("account_reauthenticate")), page["Location"])

    def primary(self):
        return EmailAddress.objects.get(user=self.user, primary=True).email

    def test_adding_an_email_asks_again(self):
        add = {"action_add": "", "email": "ada@home.example.com"}
        self.assert_asks_again(self.post(add))
        self.assertFalse(EmailAddress.objects.filter(email="ada@home.example.com").exists())
        mark_reauthenticated(self.client, self.user)
        self.post(add)
        self.assertTrue(EmailAddress.objects.filter(user=self.user, email="ada@home.example.com").exists())

    def test_changing_the_primary_email_asks_again(self):
        make_primary = {"action_primary": "", "email": "ada@work.example.com"}
        self.assert_asks_again(self.post(make_primary))
        self.assertEqual(self.primary(), "ada@example.com")
        mark_reauthenticated(self.client, self.user)
        self.post(make_primary)
        self.assertEqual(self.primary(), "ada@work.example.com")

    def test_a_confirmation_older_than_5_minutes_asks_again(self):
        mark_reauthenticated(self.client, self.user, at=time.time() - 301)
        self.assert_asks_again(self.post({"action_primary": "", "email": "ada@work.example.com"}))
        self.assertEqual(self.primary(), "ada@example.com")
