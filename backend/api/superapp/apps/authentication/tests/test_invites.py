import re
from datetime import timedelta

from allauth.account.models import EmailAddress
from django.core import mail
from django.core.mail.backends.base import BaseEmailBackend
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from .. import invites
from ..models import Invite
from .helpers import add_totp, confirm_second_factor, make_user

NEW_PASSWORD = "a-new-demo-password-42"
ORIGIN = "http://testserver"


class InviteTests(TestCase):
    def setUp(self):
        self.user = make_user("invitee@example.com", is_staff=False)
        self.user.set_unusable_password()
        self.user.save()

    def issue(self, user=None):
        request = RequestFactory().get("/", HTTP_HOST="testserver")
        invites.issue(user or self.user, request=request)
        return re.search(r"http://testserver(/accounts/invite/[^/\s]+/)", mail.outbox[-1].body).group(1)

    def test_the_link_sets_a_password_once(self):
        link = self.issue()
        self.assertEqual(Invite.objects.get().email, "invitee@example.com")
        self.assertNotIn(link.split("/")[-2], Invite.objects.get().token_hash)  # only the hash is stored

        # Opening the link uses nothing up (mail scanners); continuing swaps the token for the session. Posted as a
        # browser posts it, with CSRF checks and the page's Origin (Referrer-Policy same-origin keeps it).
        browser = self.client_class(enforce_csrf_checks=True)
        page = browser.get(link)
        self.assertContains(page, "Continue")
        self.assertEqual(page["Referrer-Policy"], "same-origin")
        response = browser.post(link, {"csrfmiddlewaretoken": page.context["csrf_token"]}, HTTP_ORIGIN=ORIGIN)
        self.assertRedirects(response, reverse("superapp_invite"), fetch_redirect_response=False)

        page = browser.get(reverse("superapp_invite"))
        response = browser.post(
            reverse("superapp_invite"),
            {
                "new_password1": NEW_PASSWORD,
                "new_password2": NEW_PASSWORD,
                "csrfmiddlewaretoken": page.context["csrf_token"],
            },
            HTTP_ORIGIN=ORIGIN,
        )
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))
        self.assertIsNotNone(self.user.email_verified)
        self.assertTrue(EmailAddress.objects.get(user=self.user).verified)
        self.assertIsNotNone(Invite.objects.get().used_at)
        self.assertEqual(self.client_class().get(link).status_code, 400)

    def test_the_token_is_worthless_after_continue(self):
        """A token read from an access log after the person continued opens nothing."""
        link = self.issue()
        self.client.post(link)
        other = self.client_class()
        self.assertEqual(other.get(link).status_code, 400)
        other.post(link)
        self.assertEqual(other.get(reverse("superapp_invite")).status_code, 400)

    def test_changing_the_email_cancels_the_invite(self):
        link = self.issue()
        self.user.email = "someone-else@example.com"
        self.user.save()
        self.assertIsNotNone(Invite.objects.get().cancelled_at)
        self.assertEqual(self.client.get(link).status_code, 400)

    def test_deactivating_cancels_the_invite_and_reactivating_does_not_revive_it(self):
        link = self.issue()
        self.user.is_active = False
        self.user.save()
        self.user.is_active = True
        self.user.save()
        self.assertIsNone(invites.pending_invite(self.user))
        self.assertEqual(self.client.get(link).status_code, 400)

    def test_an_email_change_without_signals_still_does_not_match(self):
        link = self.issue()
        type(self.user).objects.filter(pk=self.user.pk).update(email="changed@example.com")
        self.assertEqual(self.client.get(link).status_code, 400)

    def test_a_new_invite_replaces_the_old_one(self):
        first = self.issue()
        second = self.issue()
        self.assertEqual(self.client.get(first).status_code, 400)
        self.assertEqual(self.client.get(second).status_code, 200)

    def test_expired_invites_do_not_work(self):
        link = self.issue()
        Invite.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.client.get(link).status_code, 400)

    def test_admin_action_sends_invites(self):
        admin = make_user("admin@example.com", is_superuser=True)
        add_totp(admin)
        self.client.force_login(admin)
        confirm_second_factor(self.client, admin)
        response = self.client.post(
            reverse("admin:authentication_user_changelist"),
            {"action": "send_invite", "_selected_action": [self.user.pk]},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["invitee@example.com"])
        self.assertEqual(Invite.objects.get().created_by, admin)

    def test_a_failed_mail_cancels_the_invite_and_says_so(self):
        admin = make_user("admin@example.com", is_superuser=True)
        add_totp(admin)
        self.client.force_login(admin)
        confirm_second_factor(self.client, admin)
        with self.settings(EMAIL_BACKEND="superapp.apps.authentication.tests.test_invites.FailingBackend"):
            response = self.client.post(
                reverse("admin:authentication_user_changelist"),
                {"action": "send_invite", "_selected_action": [self.user.pk]},
                follow=True,
            )
        self.assertContains(response, "could not be sent")
        self.assertIsNone(invites.pending_invite(self.user))


class FailingBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        raise ConnectionRefusedError("no mail server")
