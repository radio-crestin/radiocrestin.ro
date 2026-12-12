"""The account's email addresses page (templates/account/email.html) in the admin theme's classes: each address a
choice card with its badges, the three actions on the chosen one and the add form, each posting what allauth's view
reads. radiocrestin.ro, for upstream: its daisyUI classes (btn, badge, radio) had no style in the sign-in card."""

from allauth.account.models import EmailAddress
from django.core import mail
from django.test import Client, TestCase
from django.urls import reverse

from .helpers import make_user, mark_reauthenticated


class EmailPageTests(TestCase):
    def setUp(self):
        self.user = make_user("ada@example.com")
        EmailAddress.objects.create(user=self.user, email="ada@example.com", primary=True, verified=True)
        EmailAddress.objects.create(user=self.user, email="ada@work.example.com", primary=False, verified=False)
        self.client.force_login(self.user)
        mark_reauthenticated(self.client, self.user)  # each change asks for the password first (another test's)

    def post(self, action, email):
        return self.client.post(reverse("account_email"), {action: "", "email": email})

    def test_each_address_is_a_card_with_its_badges_and_the_actions(self):
        page = self.client.get(reverse("account_email"))
        self.assertContains(page, 'class="el-choice-card"', count=2)
        self.assertContains(page, 'type="radio" class="el-radio" name="email" value="ada@work.example.com"')
        self.assertContains(page, '<span class="el-pill el-p-ok">Verified</span>', count=1)
        self.assertContains(page, '<span class="el-pill el-p-warn">Unverified</span>', count=1)
        self.assertContains(page, '<span class="el-pill el-p-neutral">Primary</span>', count=1)
        for action in ("action_primary", "action_send", "action_remove", "action_add"):
            self.assertContains(page, f'type="submit" name="{action}" class="el-btn')
        self.assertNotContains(page, "btn btn-")
        self.assertNotContains(page, "badge-outline")

    def test_adding_an_address_mails_its_link(self):
        self.post("action_add", "ada@home.example.com")
        self.assertTrue(EmailAddress.objects.filter(user=self.user, email="ada@home.example.com").exists())
        self.assertIn("ada@home.example.com", mail.outbox[-1].to)

    def test_re_sending_the_verification(self):
        self.post("action_send", "ada@work.example.com")
        self.assertIn("ada@work.example.com", mail.outbox[-1].to)

    def test_making_another_verified_address_primary(self):
        EmailAddress.objects.filter(email="ada@work.example.com").update(verified=True)
        self.post("action_primary", "ada@work.example.com")
        self.assertEqual(EmailAddress.objects.get(user=self.user, primary=True).email, "ada@work.example.com")

    def test_removing_an_address(self):
        self.post("action_remove", "ada@work.example.com")
        self.assertFalse(EmailAddress.objects.filter(email="ada@work.example.com").exists())


class PasswordCheckTests(TestCase):
    """The password check a change of the addresses passes through (account/base_reauthenticate.html)."""

    def test_its_other_ways_to_confirm_are_buttons_after_a_divider(self):
        user = make_user("ada@example.com")
        EmailAddress.objects.create(user=user, email="ada@example.com", primary=True, verified=True)  # a code to it
        client = Client()
        client.force_login(user)  # nothing confirmed yet
        page = client.get(reverse("account_reauthenticate"))
        self.assertContains(page, '<p class="el-auth-or">Alternative options</p>')
        self.assertContains(page, 'class="el-btn el-auth-submit" href="')
        self.assertNotContains(page, "divider-neutral")
        self.assertNotContains(page, "text-blue-600")
