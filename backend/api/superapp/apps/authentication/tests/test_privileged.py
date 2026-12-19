from allauth.mfa.models import Authenticator
from django.contrib.auth.models import Permission
from django.core import mail
from django.test import RequestFactory, TestCase
from django.urls import reverse

from .. import invites
from .helpers import add_totp, confirm_second_factor, make_user

CHANGELIST = "admin:authentication_user_changelist"


def grant(user, *codenames):
    user.user_permissions.add(*Permission.objects.filter(codename__in=codenames))
    return type(user).objects.get(pk=user.pk)


class PrivilegedAccountTests(TestCase):
    def setUp(self):
        # An admin with the plain Django permissions to manage users, but not a superuser.
        self.admin = grant(
            make_user("admin@example.com"), "view_user", "change_user", "view_authenticator", "delete_authenticator"
        )
        self.superuser = make_user("root@example.com", is_superuser=True)
        self.other_admin = make_user("other-admin@example.com")
        self.member = make_user("member@example.com", is_staff=False)
        for user in (self.admin, self.superuser, self.other_admin, self.member):
            add_totp(user)

    def login(self, user):
        """Signed in and confirmed with the second factor just now (step-up, step_up.py)."""
        self.client.force_login(user)
        confirm_second_factor(self.client, user)

    def password_page(self, target):
        return self.client.get(reverse("admin:auth_user_password_change", args=[target.pk]))

    def action(self, name, *targets):
        return self.client.post(
            reverse(CHANGELIST), {"action": name, "_selected_action": [target.pk for target in targets]}, follow=True
        )

    def test_only_a_superuser_sets_another_admins_password(self):
        self.login(self.admin)
        response = self.password_page(self.other_admin)
        self.assertRedirects(
            response, reverse("admin:authentication_user_change", args=[self.other_admin.pk]), target_status_code=200
        )
        response = self.client.post(
            reverse("admin:auth_user_password_change", args=[self.other_admin.pk]),
            {"password1": "taken-over-42!", "password2": "taken-over-42!", "usable_password": "true"},
        )
        self.other_admin.refresh_from_db()
        self.assertFalse(self.other_admin.check_password("taken-over-42!"))
        self.assertEqual(self.password_page(self.member).status_code, 200)

        self.login(self.superuser)
        self.assertEqual(self.password_page(self.other_admin).status_code, 200)

    def test_nobody_sets_a_password_while_an_invite_is_pending(self):
        invites.issue(self.member, request=RequestFactory().get("/", HTTP_HOST="testserver"))
        self.login(self.superuser)
        response = self.password_page(self.member)
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get(response["Location"]), "has a pending invite")
        self.assertContains(self.action("reset_second_factor", self.member), "has a pending invite")
        self.assertTrue(Authenticator.objects.filter(user=self.member).exists())

    def test_only_a_superuser_resets_another_admins_second_factor(self):
        self.login(self.admin)
        response = self.action("reset_second_factor", self.other_admin)
        self.assertContains(response, "Only a superuser can reset the second factor")
        self.assertTrue(Authenticator.objects.filter(user=self.other_admin).exists())

        self.action("reset_second_factor", self.member)
        self.assertFalse(Authenticator.objects.filter(user=self.member).exists())

        self.login(self.superuser)
        self.action("reset_second_factor", self.other_admin)
        self.assertFalse(Authenticator.objects.filter(user=self.other_admin).exists())

    def test_own_second_factor_is_not_reset_from_the_admin(self):
        self.login(self.superuser)
        self.assertContains(self.action("reset_second_factor", self.superuser), "your account")
        self.assertTrue(Authenticator.objects.filter(user=self.superuser).exists())

    def test_admins_cannot_remove_another_admins_factor_one_by_one(self):
        self.login(self.admin)
        totp = Authenticator.objects.get(user=self.other_admin)
        self.assertEqual(self.client.get(reverse("admin:mfa_authenticator_delete", args=[totp.pk])).status_code, 403)
        mine = Authenticator.objects.get(user=self.member)
        self.assertEqual(self.client.get(reverse("admin:mfa_authenticator_delete", args=[mine.pk])).status_code, 200)

    def test_authenticator_admin_never_shows_secrets(self):
        self.login(self.superuser)
        totp = Authenticator.objects.get(user=self.member)
        page = self.client.get(reverse("admin:mfa_authenticator_change", args=[totp.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, totp.data["secret"])

    def test_superuser_status_and_admin_emails_are_read_only_for_admins(self):
        self.login(self.admin)

        def edit_form(user):
            # The change URL shows admin-portal's read-only record page; its form is the "Edit" one (?_edit=1).
            return self.client.get(reverse("admin:authentication_user_change", args=[user.pk]), {"_edit": "1"})

        self.assertNotContains(edit_form(self.admin), 'name="is_superuser"')
        self.assertNotContains(edit_form(self.other_admin), 'name="email"')
        self.assertContains(edit_form(self.member), 'name="email"')

    def test_only_a_superuser_invites_another_admin(self):
        self.login(self.admin)
        self.assertContains(self.action("send_invite", self.other_admin), "Only a superuser can send an invite")
        self.assertEqual(len(mail.outbox), 0)
