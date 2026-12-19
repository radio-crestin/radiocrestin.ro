"""Another staff account's email addresses and connected social accounts in their own admins (admin.py
OwnedSignInAdmin): only a superuser adds, changes or removes them, as the User admin's email (privileged.py). An editor
with the plain model permissions could otherwise give a superuser an address of their own, or connect their own
Google account to it, then sign in as that person. The connected accounts' OAuth tokens (GuardedSocialTokenAdmin) are
superusers' only, and their values never show."""

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount, SocialApp, SocialToken
from django.contrib.auth.models import Permission
from django.test import RequestFactory, TestCase
from django.urls import reverse

from superapp.apps.admin_portal.sites import superapp_admin_site

from .helpers import add_totp, confirm_second_factor, make_user

EMAIL_PERMS = ("view_emailaddress", "add_emailaddress", "change_emailaddress", "delete_emailaddress")
SOCIAL_PERMS = ("view_socialaccount", "add_socialaccount", "change_socialaccount", "delete_socialaccount")
TOKEN_PERMS = ("view_socialtoken", "add_socialtoken", "change_socialtoken", "delete_socialtoken")
ACCESS, REFRESH = "ya29.demo-access-token-of-root", "demo-refresh-secret-of-root"
EXTRA = '{"name": "Someone"}'  # the form takes an empty object for no value


def grant(user, *codenames):
    user.user_permissions.add(*Permission.objects.filter(codename__in=codenames))
    return type(user).objects.get(pk=user.pk)


class OwnedRowsTestCase(TestCase):
    def setUp(self):
        self.editor = grant(make_user("editor@example.com"), *EMAIL_PERMS, *SOCIAL_PERMS, *TOKEN_PERMS)
        self.superuser = make_user("root@example.com", is_superuser=True)
        self.other_admin = make_user("other-admin@example.com")
        self.member = make_user("member@example.com", is_staff=False)
        for user in (self.editor, self.superuser):
            add_totp(user)

    def login(self, user):
        self.client.force_login(user)
        confirm_second_factor(self.client, user)

    def url(self, name, *args):
        return reverse(f"admin:{self.app_model}_{name}", args=args)

    def bulk(self, action, *rows):
        return self.client.post(self.url("changelist"), {"action": action, "_selected_action": [row.pk for row in rows],
                                                         "post": "yes"})  # fmt: skip


class EmailAddressAdminTests(OwnedRowsTestCase):
    app_model = "account_emailaddress"

    def setUp(self):
        super().setUp()
        self.roots = EmailAddress.objects.create(user=self.superuser, email="root@example.com", primary=True,
                                                 verified=True)  # fmt: skip
        self.pending = EmailAddress.objects.create(user=self.other_admin, email="other@elsewhere.example")
        self.members = EmailAddress.objects.create(user=self.member, email="member@example.com", verified=True)

    def add(self, user, email):
        return self.client.post(self.url("add"), {"user": user.pk, "email": email, "_save": "Save"})

    def edit(self, row, user, email):
        return self.client.post(self.url("change", row.pk), {"user": user.pk, "email": email, "_save": "Save"})

    def test_an_editor_cant_give_a_superuser_an_address(self):
        self.login(self.editor)
        response = self.add(self.superuser, "attacker@example.com")
        self.assertFalse(EmailAddress.objects.filter(email="attacker@example.com").exists())
        self.assertContains(response, "Only a superuser can change the email address", status_code=422)  # the form

    def test_nor_change_move_or_remove_a_staff_accounts_address(self):
        self.login(self.editor)
        change = self.edit(self.roots, self.superuser, "attacker@example.com")
        self.assertEqual(change.status_code, 403)
        moved = self.edit(self.members, self.superuser, "member@example.com")
        self.assertContains(moved, "Only a superuser can change the email address", status_code=200)
        self.assertEqual(self.client.post(self.url("delete", self.roots.pk), {"post": "yes"}).status_code, 403)
        self.assertEqual(self.bulk("delete_selected", self.roots, self.members).status_code, 403)
        self.assertEqual(self.bulk("make_verified", self.pending).status_code, 403)
        self.roots.refresh_from_db()
        self.pending.refresh_from_db()
        self.members.refresh_from_db()
        self.assertEqual((self.roots.email, self.members.user), ("root@example.com", self.member))
        self.assertFalse(self.pending.verified)
        self.assertTrue(EmailAddress.objects.filter(pk=self.members.pk).exists())

    def test_a_members_addresses_stay_the_editors_to_manage(self):
        self.login(self.editor)
        self.assertEqual(self.add(self.member, "member2@example.com").status_code, 302)
        self.assertEqual(self.bulk("delete_selected", self.members).status_code, 302)
        self.assertFalse(EmailAddress.objects.filter(pk=self.members.pk).exists())

    def test_a_superuser_may(self):
        self.login(self.superuser)
        self.assertEqual(self.add(self.other_admin, "other-admin2@example.com").status_code, 302)
        self.assertEqual(self.bulk("make_verified", self.pending).status_code, 302)
        self.pending.refresh_from_db()
        self.assertTrue(self.pending.verified)

    def test_only_a_superuser_imports(self):
        admin = superapp_admin_site._registry[EmailAddress]
        request = RequestFactory().get("/")
        request.user = self.editor
        self.assertFalse(admin.has_import_permission(request))
        request.user = self.superuser
        # radiocrestin.ro: nobody imports into the accounts' admins (admin_exchange.py NoImportExport).
        self.assertFalse(admin.has_import_permission(request))


class SocialAccountAdminTests(OwnedRowsTestCase):
    app_model = "socialaccount_socialaccount"

    def setUp(self):
        super().setUp()
        self.roots = SocialAccount.objects.create(user=self.superuser, provider="google", uid="root-uid")

    def connect(self, user, uid):
        return self.client.post(self.url("add"), {"user": user.pk, "provider": "google", "uid": uid,
                                                  "extra_data": EXTRA, "_save": "Save"})  # fmt: skip

    def test_an_editor_cant_connect_their_google_account_to_a_superuser(self):
        self.login(self.editor)
        response = self.connect(self.superuser, "attacker-uid")
        self.assertFalse(SocialAccount.objects.filter(uid="attacker-uid").exists())
        self.assertContains(response, "Only a superuser can change the connected accounts", status_code=422)

    def test_nor_change_or_remove_one(self):
        self.login(self.editor)
        change = self.client.post(self.url("change", self.roots.pk), {"user": self.superuser.pk, "provider": "google",
                                                                     "uid": "attacker-uid", "extra_data": EXTRA,
                                                                     "_save": "Save"})  # fmt: skip
        self.assertEqual(change.status_code, 403)
        self.assertEqual(self.client.post(self.url("delete", self.roots.pk), {"post": "yes"}).status_code, 403)
        self.assertEqual(self.bulk("delete_selected", self.roots).status_code, 403)
        self.roots.refresh_from_db()
        self.assertEqual(self.roots.uid, "root-uid")

    def test_a_members_and_a_superusers_way(self):
        self.login(self.editor)
        self.assertEqual(self.connect(self.member, "member-uid").status_code, 302)
        self.login(self.superuser)
        self.assertEqual(self.connect(self.other_admin, "other-admin-uid").status_code, 302)


class SocialTokenAdminTests(OwnedRowsTestCase):
    app_model = "socialaccount_socialtoken"

    def setUp(self):
        super().setUp()
        app = SocialApp.objects.create(provider="google", name="Google", client_id="demo-client", secret="demo-secret")
        account = SocialAccount.objects.create(user=self.superuser, provider="google", uid="root-uid")
        self.token = SocialToken.objects.create(app=app, account=account, token=ACCESS, token_secret=REFRESH)

    def assert_no_token(self, response):
        body = response.content.decode()
        self.assertNotIn(ACCESS[:20], body)
        self.assertNotIn(REFRESH, body)

    def test_staff_with_every_permission_neither_see_nor_touch_them(self):
        self.login(self.editor)
        for page in (self.url("changelist"), self.url("change", self.token.pk), self.url("add")):
            response = self.client.get(page)
            self.assertEqual(response.status_code, 403, page)
            self.assert_no_token(response)
        self.assertEqual(self.client.post(self.url("delete", self.token.pk), {"post": "yes"}).status_code, 403)
        self.assertTrue(SocialToken.objects.filter(pk=self.token.pk).exists())

    def test_a_superuser_sees_them_masked_and_adds_none(self):
        self.login(self.superuser)
        listing = self.client.get(self.url("changelist"))
        self.assertEqual(listing.status_code, 200)
        self.assert_no_token(listing)
        record = self.client.get(self.url("change", self.token.pk))
        self.assertEqual(record.status_code, 200)
        self.assert_no_token(record)
        self.assertContains(record, "••••••••")
        self.assertEqual(self.client.get(self.url("add")).status_code, 403)
        admin = superapp_admin_site._registry[SocialToken]
        request = RequestFactory().get("/")
        request.user = self.superuser
        self.assertFalse(admin.has_import_permission(request))

    def test_a_superuser_may_remove_one(self):
        self.login(self.superuser)
        self.assertEqual(self.client.post(self.url("delete", self.token.pk), {"post": "yes"}).status_code, 302)
        self.assertFalse(SocialToken.objects.filter(pk=self.token.pk).exists())
