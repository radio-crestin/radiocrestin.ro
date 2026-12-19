from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from .. import roles
from ..checks import check_roles
from ..models import RoleGroup
from .helpers import confirm_second_factor, make_user

ROLES = [
    {"key": "viewer", "name": "Read only", "permissions": ["*.view_*"], "exclude": ["mfa.*"]},
    {"key": "editor", "name": "Editor", "permissions": ["auth.change_group", "authentication.change_user"]},
    {"key": "admin", "name": "Administrator", "permissions": ["authentication.*", "auth.*"], "staff": True},
    {"key": "member", "name": "Member", "permissions": [], "staff": False},
]


def perms(group):
    return {f"{app}.{name}" for app, name in group.permissions.values_list("content_type__app_label", "codename")}


@override_settings(SUPERAPP_ROLES=ROLES)
class RoleSyncTests(TestCase):
    def setUp(self):
        roles.sync()

    def group(self, key):
        return RoleGroup.objects.get(key=key).group

    def test_each_role_is_a_group_holding_its_own_and_the_lower_roles_permissions(self):
        viewer, editor, admin = self.group("viewer"), self.group("editor"), self.group("admin")
        self.assertEqual(viewer.name, "Read only")
        self.assertIn("authentication.view_user", perms(viewer))
        self.assertNotIn("mfa.view_authenticator", perms(viewer))  # excluded
        self.assertNotIn("authentication.change_user", perms(viewer))
        self.assertTrue(perms(viewer) < perms(editor))
        self.assertIn("authentication.change_user", perms(editor))
        self.assertTrue(perms(editor) < perms(admin))
        self.assertIn("auth.delete_group", perms(admin))

    def test_sync_takes_away_what_is_no_longer_declared_and_is_idempotent(self):
        viewer = self.group("viewer")
        viewer.permissions.add(Permission.objects.get(codename="delete_user"))
        report = roles.sync()
        self.assertEqual(report.removed["viewer"], ["authentication.delete_user"])
        self.assertNotIn("authentication.delete_user", perms(viewer))
        self.assertFalse(roles.sync().changed)

    def test_dry_run_changes_nothing(self):
        viewer = self.group("viewer")
        viewer.permissions.clear()
        report = roles.sync(dry_run=True)
        self.assertTrue(report.added["viewer"])
        self.assertEqual(perms(viewer), set())

    def test_a_renamed_role_renames_its_group_and_a_retired_role_loses_its_group(self):
        user = make_user("viewer@example.com", role="viewer")
        renamed = [{**ROLES[0], "name": "Readers"}, ROLES[1]]
        with self.settings(SUPERAPP_ROLES=renamed):
            report = roles.sync()
        self.assertEqual(report.renamed_groups, [("Read only", "Readers")])
        self.assertEqual(self.group("viewer").name, "Readers")
        self.assertTrue(user.groups.filter(name="Readers").exists())
        self.assertIn("Administrator", report.retired_groups)
        self.assertFalse(Group.objects.filter(name="Administrator").exists())
        self.assertFalse(RoleGroup.objects.filter(key="admin").exists())

    def test_turning_roles_off_removes_their_groups(self):
        with self.settings(SUPERAPP_ROLES=[]):
            roles.sync()
        self.assertFalse(RoleGroup.objects.exists())
        self.assertFalse(Group.objects.filter(name__in=["Read only", "Editor"]).exists())

    def test_an_existing_group_named_like_a_role_is_adopted(self):
        RoleGroup.objects.all().delete()
        kept = Group.objects.get(name="Editor")
        roles.sync()
        self.assertEqual(self.group("editor").pk, kept.pk)

    def test_permissions_of_apps_no_longer_installed_are_left_out(self):
        from django.contrib.contenttypes.models import ContentType

        gone = ContentType.objects.create(app_label="gone_app", model="thing")
        Permission.objects.create(content_type=gone, codename="view_thing", name="Can view thing")
        roles.sync()
        self.assertNotIn("gone_app.view_thing", perms(self.group("viewer")))

    def test_sync_roles_command(self):
        call_command("sync_roles", "--dry-run", stdout=(out := _Out()))
        self.assertIn("Nothing to change.", out.text)
        self.assertIn("viewer (Read only)", out.text)


class _Out:
    def __init__(self):
        self.text = ""

    def write(self, value):
        self.text += value

    def flush(self):
        pass


@override_settings(SUPERAPP_ROLES=ROLES)
class RoleMembershipTests(TestCase):
    def setUp(self):
        roles.sync()

    def test_saving_an_account_puts_it_in_its_role_group_only(self):
        other = Group.objects.create(name="Newsletter")
        user = make_user("a@example.com", is_staff=False)
        user.groups.add(other)
        user.role = "editor"
        user.save()
        self.assertEqual(set(user.groups.values_list("name", flat=True)), {"Editor", "Newsletter"})
        self.assertTrue(user.is_staff)
        self.assertTrue(type(user).objects.get(pk=user.pk).has_perm("authentication.change_user"))
        user.role = "viewer"
        user.save()
        self.assertEqual(set(user.groups.values_list("name", flat=True)), {"Read only", "Newsletter"})
        user = type(user).objects.get(pk=user.pk)
        self.assertFalse(user.has_perm("authentication.change_user"))
        self.assertTrue(user.has_perm("authentication.view_user"))

    def test_the_role_decides_staff_and_taking_it_away_ends_admin_access(self):
        user = make_user("m@example.com", role="member")
        self.assertFalse(user.is_staff)
        user.role = "admin"
        user.save()
        self.assertTrue(user.is_staff)
        user.role = ""
        user.save()
        self.assertFalse(user.is_staff)
        self.assertFalse(user.groups.exists())

    def test_sync_puts_accounts_changed_without_save_in_their_role_group(self):
        user = make_user("q@example.com")
        type(user).objects.filter(pk=user.pk).update(role="viewer")
        roles.sync()
        self.assertTrue(user.groups.filter(name="Read only").exists())

    def test_assignable_roles_go_up_to_the_actors_own(self):
        editor = make_user("e@example.com", role="editor")
        superuser = make_user("s@example.com", is_superuser=True)
        self.assertEqual([r.key for r in roles.assignable(editor)], ["viewer", "editor"])
        self.assertEqual(roles.assignable(editor, editor), [])
        self.assertEqual(len(roles.assignable(superuser)), 4)
        admin = make_user("ad@example.com", role="admin")
        self.assertFalse(roles.may_change_role(editor, admin))
        self.assertTrue(roles.may_change_role(admin, editor))
        self.assertFalse(roles.may_change_role(admin, admin))


@override_settings(SUPERAPP_ROLES=ROLES)
class RoleAdminTests(TestCase):
    def setUp(self):
        roles.sync()
        self.admin = make_user("admin@example.com", role="admin")
        self.target = make_user("target@example.com", role="viewer")

    def login(self, user):
        self.client.force_login(user)
        confirm_second_factor(self.client, user)

    def change(self, user, **data):
        page = self.client.get(reverse("admin:authentication_user_change", args=[user.pk]))
        form = page.context["adminform"].form
        values = {
            name: form[name].value() for name in form.fields if form[name].value() is not None and name != "password"
        }
        values.update(data)
        for key in ("groups", "user_permissions"):
            values.setdefault(key, [])
        return self.client.post(reverse("admin:authentication_user_change", args=[user.pk]), values)

    def test_role_field_offers_roles_up_to_the_admins_own(self):
        self.login(self.admin)
        page = self.client.get(reverse("admin:authentication_user_change", args=[self.target.pk]))
        self.assertEqual(page.status_code, 200)
        field = page.context["adminform"].form.fields["role"]
        self.assertEqual([key for key, _ in field.choices], ["", "viewer", "editor", "admin", "member"][:4])
        self.assertNotIn("groups", page.context["adminform"].form.fields)  # read only for non-superusers

    def test_an_admin_changes_a_lower_accounts_role_and_its_group_follows(self):
        self.login(self.admin)
        response = self.change(self.target, role="editor")
        self.assertEqual(response.status_code, 302, getattr(response, "context", {}) and response.context.get("errors"))
        self.target.refresh_from_db()
        self.assertEqual(self.target.role, "editor")
        self.assertEqual(list(self.target.groups.values_list("name", flat=True)), ["Editor"])

    def test_nobody_changes_their_own_role(self):
        self.login(self.admin)
        page = self.client.get(reverse("admin:authentication_user_change", args=[self.admin.pk]))
        self.assertNotIn("role", page.context["adminform"].form.fields)

    def test_a_superuser_keeps_role_groups_when_saving_other_groups(self):
        root = make_user("root@example.com", is_superuser=True)
        self.login(root)
        other = Group.objects.create(name="Newsletter")
        response = self.change(self.target, groups=[other.pk])
        self.assertEqual(response.status_code, 302)
        self.assertEqual(set(self.target.groups.values_list("name", flat=True)), {"Read only", "Newsletter"})

    def test_a_role_group_is_read_only_and_cannot_be_deleted(self):
        root = make_user("root@example.com", is_superuser=True)
        self.login(root)
        group = RoleGroup.objects.get(key="viewer").group
        page = self.client.get(reverse("admin:auth_group_change", args=[group.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("permissions", page.context["adminform"].form.fields)
        self.assertEqual(self.client.get(reverse("admin:auth_group_delete", args=[group.pk])).status_code, 403)

    def test_roles_page_lists_each_role(self):
        self.login(self.admin)
        page = self.client.get(reverse("admin:authentication_roles"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'data-role="viewer"')
        self.assertContains(page, "in sync")
        self.assertEqual([row["role"].key for row in page.context["rows"]], ["viewer", "editor", "admin", "member"])

    def test_roles_page_needs_the_group_view_permission(self):
        member = make_user("v@example.com", role="viewer")
        RoleGroup.objects.get(key="viewer").group.permissions.remove(Permission.objects.get(codename="view_group"))
        self.login(member)
        self.assertEqual(self.client.get(reverse("admin:authentication_roles")).status_code, 403)


class RoleSettingsTests(TestCase):
    @override_settings(SUPERAPP_ROLES=None)
    def test_roles_are_off_by_default(self):
        self.assertFalse(roles.enabled())
        user = make_user("plain@example.com")
        self.assertEqual(user.role, "")
        self.assertFalse(user.groups.exists())
        roles.sync()  # (groups of roles a project declared before are removed)
        self.assertFalse(roles.sync().changed)
        self.assertFalse(RoleGroup.objects.exists())

    def test_bad_settings_are_reported(self):
        for bad in (
            [{"name": "No key"}],
            [{"key": "a"}, {"key": "a"}],
            [{"key": "a", "permissions": "*.view_*"}],
            [{"key": "a", "colour": "red"}],
        ):
            with self.subTest(bad=bad), self.settings(SUPERAPP_ROLES=bad):
                with self.assertRaises(ImproperlyConfigured):
                    roles.configured()
                self.assertEqual([error.id for error in check_roles()], ["authentication.E010"])

    def test_a_scoped_role_without_scoping_is_a_warning(self):
        with self.settings(SUPERAPP_ROLES=[{"key": "a", "scoped": True}], SUPERAPP_SCOPE_MODEL=None):
            self.assertEqual([error.id for error in check_roles()], ["authentication.W010"])
