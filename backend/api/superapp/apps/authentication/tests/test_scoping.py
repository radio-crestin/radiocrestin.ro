"""Scoping, with Django's groups standing in for a project's scope model (sites, branches, tenants...): an account's
scopes are the groups it is in, RoleGroup lies at its group and User at its groups (a many-to-many path)."""

from django.contrib import admin
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, TestCase, override_settings

from .. import roles, scoping
from ..checks import check_scoping
from ..models import RoleGroup, User
from .helpers import make_user

ROLES = [
    {"key": "site_admin", "name": "Site administrator", "permissions": ["authentication.*"], "scoped": True},
    {"key": "admin", "name": "Administrator", "permissions": ["authentication.*"]},
]


def groups_of(user):
    return Group.objects.filter(user=user, name__in=["North", "South"])


SCOPED = {
    "SUPERAPP_ROLES": ROLES,
    "SUPERAPP_SCOPE_MODEL": "auth.Group",
    "SUPERAPP_SCOPES_FOR_USER": "superapp.apps.authentication.tests.test_scoping.groups_of",
    "SUPERAPP_SCOPE_PATHS": {"authentication.RoleGroup": ("group",), "authentication.User": ("groups",)},
}


@override_settings(**SCOPED)
class ScopingTests(TestCase):
    def setUp(self):
        roles.sync()
        self.north, self.south = Group.objects.create(name="North"), Group.objects.create(name="South")
        self.in_north = RoleGroup.objects.create(key="x-north", group=self.north)
        self.in_south = RoleGroup.objects.create(key="x-south", group=self.south)
        self.site_admin = make_user("site@example.com", role="site_admin")
        self.site_admin.groups.add(self.north)
        self.admin = make_user("admin@example.com", role="admin")
        self.nobody = make_user("none@example.com")
        self.nobody.user_permissions.add(*Permission.objects.filter(content_type__app_label="authentication"))

    def fresh(self, user):
        return User.objects.get(pk=user.pk)

    def test_a_scoped_role_sees_only_its_scopes(self):
        user = self.fresh(self.site_admin)
        self.assertEqual(scoping.user_scope(user).ids, {self.north.pk})
        rows = scoping.visible_to(RoleGroup.objects.filter(key__startswith="x-"), user)
        self.assertEqual(list(rows), [self.in_north])

    def test_an_unscoped_role_and_superusers_see_everything(self):
        for user in (self.fresh(self.admin), make_user("root@example.com", is_superuser=True)):
            self.assertTrue(scoping.user_scope(user).all)
            self.assertEqual(scoping.visible_to(RoleGroup.objects.filter(key__startswith="x-"), user).count(), 2)

    def test_an_account_without_a_role_is_limited_and_inactive_ones_see_nothing(self):
        user = self.fresh(self.nobody)
        self.assertEqual(scoping.user_scope(user).ids, frozenset())
        self.assertEqual(scoping.visible_to(RoleGroup.objects.all(), user).count(), 0)
        self.site_admin.is_active = False
        self.assertEqual(scoping.user_scope(self.site_admin), scoping.NO_SCOPE)

    def test_visible_to_needs_the_model_permission(self):
        user = self.fresh(self.site_admin)
        self.assertEqual(scoping.visible_to(Group.objects.all(), user).count(), 0)  # no auth.view_group

    def test_object_permissions_follow_the_scope(self):
        user = self.fresh(self.site_admin)
        self.assertTrue(user.has_perm("authentication.change_rolegroup", self.in_north))
        self.assertFalse(user.has_perm("authentication.change_rolegroup", self.in_south))
        self.assertTrue(user.has_perm("authentication.change_rolegroup"))  # model level: unchanged
        self.assertFalse(user.has_perm("authentication.delete_invite", self.in_north))  # permission of another model

    def test_a_many_to_many_path(self):
        user = self.fresh(self.site_admin)
        colleague = make_user("colleague@example.com")
        colleague.groups.add(self.north)
        stranger = make_user("stranger@example.com")
        stranger.groups.add(self.south)
        visible = scoping.visible_to(User.objects.all(), user)
        self.assertIn(colleague, visible)
        self.assertNotIn(stranger, visible)
        self.assertTrue(user.has_perm("authentication.change_user", colleague))
        self.assertFalse(user.has_perm("authentication.change_user", stranger))
        visible.filter(pk=stranger.pk).delete()  # deletable (no distinct())

    def test_ensure_may_and_ensure_visible(self):
        user = self.fresh(self.site_admin)
        scoping.ensure_may(user, "authentication.change_rolegroup", self.north.pk)
        with self.assertRaises(PermissionDenied):
            scoping.ensure_may(user, "authentication.change_rolegroup", self.south.pk)
        with self.assertRaises(PermissionDenied):
            scoping.ensure_may(user, "auth.change_group")
        scoping.ensure_visible(RoleGroup, [self.in_north.pk], user)
        with self.assertRaises(PermissionDenied):
            scoping.ensure_visible(RoleGroup, [self.in_north.pk, self.in_south.pk], user)

    def test_placed_in_scope_reads_the_object_as_changed(self):
        user = self.fresh(self.site_admin)
        moved = RoleGroup(key="x-new", group=self.south)
        self.assertFalse(scoping.placed_in_scope(user, moved))
        moved.group = self.north
        self.assertTrue(scoping.placed_in_scope(user, moved))

    def test_an_undeclared_model_is_refused_and_the_backend_says_nothing(self):
        user = self.fresh(self.site_admin)
        with self.assertRaises(scoping.UndeclaredScopeError):
            scoping.visible_to(Permission.objects.all(), user)
        self.assertFalse(scoping.ScopeBackend().has_perm(user, "auth.view_permission", Permission.objects.first()))

    def test_scope_model_rows_are_their_own_scope(self):
        self.assertEqual(scoping.scope_paths(Group), ("pk",))

    def test_the_scope_is_kept_for_the_request_and_forgotten_on_demand(self):
        user = self.fresh(self.site_admin)
        scoping.user_scope(user)
        user.groups.add(self.south)
        self.assertEqual(scoping.user_scope(user).ids, {self.north.pk})
        scoping.forget(user)
        self.assertEqual(scoping.user_scope(user).ids, {self.north.pk, self.south.pk})

    def test_checks_pass_and_report_a_wrong_path(self):
        def ours(errors):  # (a project's own models declare paths to its real scope model, not to Group)
            return [error.id for error in errors if "authentication." in error.msg or "E012" not in error.id]

        self.assertEqual(ours(check_scoping()), [])
        with self.settings(SUPERAPP_SCOPE_PATHS={"authentication.RoleGroup": ("key",)}):
            self.assertEqual(ours(check_scoping()), ["authentication.E012"])
        with self.settings(SUPERAPP_SCOPE_MODEL="nowhere.Model"):
            self.assertEqual([e.id for e in check_scoping()], ["authentication.E011"])


class _RoleGroupAdmin(scoping.ScopedAdminMixin, admin.ModelAdmin):
    list_filter = ["group"]


@override_settings(**SCOPED)
class ScopedAdminTests(TestCase):
    def setUp(self):
        roles.sync()
        self.north, self.south = Group.objects.create(name="North"), Group.objects.create(name="South")
        self.in_north = RoleGroup.objects.create(key="x-north", group=self.north)
        self.in_south = RoleGroup.objects.create(key="x-south", group=self.south)
        user = make_user("site@example.com", role="site_admin")
        user.groups.add(self.north)
        self.request = RequestFactory().get("/")
        self.request.user = User.objects.get(pk=user.pk)
        self.model_admin = _RoleGroupAdmin(RoleGroup, admin.site)

    def test_list_objects_and_choices_stay_in_scope(self):
        rows = self.model_admin.get_queryset(self.request).filter(key__startswith="x-")
        self.assertEqual(list(rows), [self.in_north])
        self.assertTrue(self.model_admin.has_change_permission(self.request, self.in_north))
        self.assertFalse(self.model_admin.has_change_permission(self.request, self.in_south))
        field = self.model_admin.formfield_for_dbfield(RoleGroup._meta.get_field("group"), self.request)
        self.assertEqual(list(field.queryset), [self.north])
        filters = self.model_admin.get_list_filter(self.request)
        self.assertEqual(filters[0][1], admin.RelatedOnlyFieldListFilter)

    def test_a_save_outside_the_scope_is_refused(self):
        obj = RoleGroup(key="x-elsewhere", group=self.south)
        with self.assertRaises(PermissionDenied):
            self.model_admin.save_model(self.request, obj, None, False)
        self.assertFalse(RoleGroup.objects.filter(key="x-elsewhere").exists())


class ScopingOffTests(TestCase):
    @override_settings(SUPERAPP_SCOPE_MODEL=None, SUPERAPP_ROLES=None)
    def test_off_by_default(self):
        user = make_user("plain@example.com")
        self.assertFalse(scoping.enabled())
        self.assertTrue(scoping.user_scope(user).all)
        self.assertEqual(list(scoping.scope_filter(Group.objects.all(), user)), list(Group.objects.all()))
        self.assertFalse(scoping.ScopeBackend().has_perm(user, "auth.view_group", Group.objects.create(name="G")))
        self.assertEqual(check_scoping(), [])
