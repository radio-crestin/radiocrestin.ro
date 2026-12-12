"""No import or export on the accounts' admins (admin_exchange.py), no adding what sign-in writes, and no more
privilege through the theme's paths: a staff account that isn't a superuser makes nobody a superuser, gives no role
above its own and changes no role's group, whether through an import, the one-field dialog or the drawer's form."""

from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .. import roles
from ..models import RoleGroup
from .helpers import confirm_second_factor, directory_sign_in_on, make_user
from .test_roles import ROLES

# The directory connection's list answers 404 while directory sign-in is off (SUPERAPP_DIRECTORY_SIGN_IN).
ACCOUNT_LISTS = ["authentication_user", "auth_group", "authentication_invite", "account_emailaddress",
                 "mfa_authenticator", "socialaccount_socialaccount"]


def grant(user, *codenames):
    user.user_permissions.add(*Permission.objects.filter(codename__in=codenames))
    return type(user).objects.get(pk=user.pk)


class Signed(TestCase):
    def login(self, user):
        self.client.force_login(user)
        confirm_second_factor(self.client, user)


class NoImportExportTests(Signed):
    def setUp(self):
        self.root = make_user("root@example.com", is_superuser=True)
        self.login(self.root)

    def test_account_lists_offer_neither_and_their_urls_answer_403(self):
        self.assert_neither(ACCOUNT_LISTS)

    @override_settings(**directory_sign_in_on())
    def test_the_directory_connections_list_offers_neither(self):
        self.assert_neither(["authentication_directoryconnection"])

    def assert_neither(self, lists):
        for name in lists:
            with self.subTest(name):
                page = self.client.get(reverse(f"admin:{name}_changelist"))
                self.assertEqual(page.status_code, 200)
                for kind in ("import", "export"):
                    url = reverse(f"admin:{name}_{kind}")
                    self.assertNotContains(page, f'href="{url}')
                    self.assertEqual(self.client.get(url).status_code, 403)

    def test_an_import_making_a_superuser_or_rewriting_a_group_is_refused(self):
        member = make_user("member@example.com", is_staff=False)
        group = Group.objects.create(name="Editors")
        everything = ",".join(str(pk) for pk in Permission.objects.values_list("pk", flat=True)[:5])
        for name, csv in (
            ("authentication_user", f"id,email,is_superuser,is_staff\n{member.pk},{member.email},1,1\n"),
            ("auth_group", f'id,name,permissions\n{group.pk},Editors,"{everything}"\n'),
        ):
            with self.subTest(name):
                upload = SimpleUploadedFile("rows.csv", csv.encode(), content_type="text/csv")
                response = self.client.post(reverse(f"admin:{name}_import"), {"format": "0", "import_file": upload})
                self.assertEqual(response.status_code, 403)
        member.refresh_from_db()
        self.assertFalse(member.is_superuser or member.is_staff)
        self.assertFalse(group.permissions.exists())


class WrittenAtSignInTests(Signed):
    def test_staff_add_no_email_address_social_account_or_token(self):
        self.login(make_user("root@example.com", is_superuser=True))
        for name in ("account_emailaddress", "socialaccount_socialaccount", "socialaccount_socialtoken"):
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(f"admin:{name}_add")).status_code, 403)


class SuperusersChangeTests(Signed):
    """Email addresses and social sign-ins: staff with every Django permission on them only view them."""

    def setUp(self):
        from allauth.account.models import EmailAddress

        self.member = make_user("member@example.com", is_staff=False)
        self.address = EmailAddress.objects.create(user=self.member, email=self.member.email, verified=True)
        self.staff = grant(make_user("staff@example.com"), *[
            f"{verb}_{model}" for verb in ("view", "add", "change") for model in ("emailaddress", "socialapp")
        ])
        self.login(self.staff)

    def test_staff_may_view_but_not_change_an_email_address(self):
        url = reverse("admin:account_emailaddress_change", args=[self.address.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {"user": self.member.pk, "email": "taken@example.com", "verified": "on", "primary": "on"})
        self.address.refresh_from_db()
        self.assertEqual(self.address.email, "member@example.com")
        field = reverse("admin:account_emailaddress_field", args=[self.address.pk, "email"])
        self.assertEqual(self.client.post(field, {"email": "taken@example.com"}).status_code, 403)

    def test_staff_add_no_social_application(self):
        self.assertEqual(self.client.get(reverse("admin:socialaccount_socialapp_add")).status_code, 403)

    def test_a_superuser_still_changes_them(self):
        self.login(make_user("root@example.com", is_superuser=True))
        url = reverse("admin:account_emailaddress_field", args=[self.address.pk, "verified"])
        self.assertEqual(self.client.get(url).status_code, 200)


class ThemePathsTests(Signed):
    """A staff account with the plain permission to change users, not a superuser."""

    def setUp(self):
        self.admin = grant(make_user("admin@example.com"), "view_user", "change_user")
        self.member = make_user("member@example.com", is_staff=False)
        self.login(self.admin)

    def field(self, user, name, value):
        url = reverse("admin:authentication_user_field", args=[user.pk, name])
        return self.client.get(url), self.client.post(url, {name: value})

    def test_the_one_field_dialog_makes_nobody_a_superuser(self):
        page, posted = self.field(self.member, "is_superuser", "on")
        self.assertEqual(page.status_code, 404)
        self.assertEqual(posted.status_code, 403)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_superuser)

    def test_the_drawer_form_makes_nobody_a_superuser(self):
        url = reverse("admin:authentication_user_change", args=[self.member.pk]) + "?_edit=1"
        form = self.client.get(url).context["adminform"].form
        self.assertNotIn("is_superuser", form.fields)
        values = {name: form[name].value() for name in form.fields if form[name].value() is not None}
        values.update({"is_superuser": "on", "groups": [], "user_permissions": []})
        self.client.post(url, values)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_superuser)


@override_settings(SUPERAPP_ROLES=ROLES)
class ThemePathsWithRolesTests(Signed):
    def setUp(self):
        roles.sync()
        self.editor = make_user("editor@example.com", role="editor")
        self.target = make_user("target@example.com", role="viewer")
        self.login(self.editor)

    def test_the_one_field_dialog_gives_no_role_above_the_editors_own(self):
        url = reverse("admin:authentication_user_field", args=[self.target.pk, "role"])
        self.client.post(url, {"role": "admin"})
        self.target.refresh_from_db()
        self.assertEqual(self.target.role, "viewer")
        self.assertFalse(self.target.groups.filter(name="Administrator").exists())

    def test_the_one_field_dialog_changes_no_role_of_ones_own(self):
        url = reverse("admin:authentication_user_field", args=[self.editor.pk, "role"])
        self.assertEqual(self.client.post(url, {"role": "admin"}).status_code, 403)
        self.editor.refresh_from_db()
        self.assertEqual(self.editor.role, "editor")

    def test_a_roles_group_keeps_its_permissions(self):
        group = RoleGroup.objects.get(key="viewer").group
        before = set(group.permissions.values_list("pk", flat=True))
        delete_user = Permission.objects.get(codename="delete_user")
        url = reverse("admin:auth_group_field", args=[group.pk, "permissions"])
        self.assertEqual(self.client.post(url, {"permissions": [*before, delete_user.pk]}).status_code, 403)
        self.assertEqual(set(group.permissions.values_list("pk", flat=True)), before)
