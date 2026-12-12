from contextlib import contextmanager
from unittest import mock

from django.contrib.admin import AdminSite
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import URLPattern, reverse
from unfold.admin import ModelAdmin as UnfoldModelAdmin
from unfold.dataclasses import ActionDialog

from ..admin import SuperAppModelAdmin
from ..checks import post_only_action_errors
from ..package import here
from ..utils.post_actions import runs_on_post, shows_own_page
from .urls import CALLS, GroupActionsAdmin, test_site

URLS = here(".tests.urls")


def _user(name, **flags):
    # Works with custom user models (e-mail or username as USERNAME_FIELD).
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    return user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})


def _url(name, *args):
    return reverse(f"post_actions_test:auth_group_{name}", args=args)


class RunsOnPostTests(TestCase):
    def test_plain_action_runs_on_post(self):
        self.assertTrue(runs_on_post(lambda: None))

    def test_dialog_and_own_page_are_exempt(self):
        def with_dialog():
            pass

        with_dialog.dialog = ActionDialog(title="x")
        self.assertFalse(runs_on_post(with_dialog))
        self.assertFalse(runs_on_post(shows_own_page(lambda: None)))


class SettingTests(TestCase):
    def _guarded_names(self, admin):
        return sorted({url.name for url in admin.get_urls() if getattr(url.callback, "post_only", False)})

    def test_on_by_default(self):
        admin = type("Plain", (GroupActionsAdmin,), {})(Group, test_site)
        self.assertEqual(
            self._guarded_names(admin),
            ["auth_group_remove_detail", "auth_group_touch_detail", "auth_group_touch_hidden", "auth_group_touch_list"],
        )

    def test_admin_can_opt_out(self):
        admin = type("OptOut", (GroupActionsAdmin,), {"post_only_actions": False})(Group, test_site)
        self.assertEqual(self._guarded_names(admin), [])

    def test_admin_without_actions(self):
        admin = SuperAppModelAdmin(Group, test_site)
        admin.post_only_actions = True
        self.assertTrue(admin.get_urls())


@override_settings(ROOT_URLCONF=URLS)
class PostOnlyActionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.group = Group.objects.create(name="Reviewers")
        cls.boss = _user("boss", is_staff=True, is_superuser=True)

    def setUp(self):
        CALLS.clear()
        self.client.force_login(self.boss)

    def test_get_shows_confirmation_and_runs_nothing(self):
        response = self.client.get(_url("touch_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-action-confirm")
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, "Touch all")
        self.assertEqual(CALLS, [])

    def test_post_runs_the_action(self):
        response = self.client.post(_url("touch_list"))
        self.assertEqual(response.content, b"done")
        self.assertEqual(CALLS, ["list"])

    def test_post_without_csrf_token_is_refused(self):
        client = self.client_class(enforce_csrf_checks=True)
        client.force_login(self.boss)
        self.assertEqual(client.post(_url("touch_list")).status_code, 403)
        self.assertEqual(CALLS, [])

    def test_other_methods_are_not_allowed(self):
        self.assertEqual(self.client.put(_url("touch_list")).status_code, 405)
        self.assertEqual(CALLS, [])

    def test_own_page_action_still_runs_on_get(self):
        response = self.client.get(_url("open_page"))
        self.assertEqual(response.content, b"page")
        self.assertEqual(CALLS, ["page"])

    def test_detail_confirmation_names_the_record(self):
        response = self.client.get(_url("touch_detail", self.group.pk))
        self.assertContains(response, "Reviewers")
        self.assertContains(response, _url("change", self.group.pk))
        self.assertEqual(CALLS, [])

    def test_detail_of_missing_record_is_404(self):
        self.assertEqual(self.client.get(_url("touch_detail", 999999)).status_code, 404)

    def test_danger_action_gets_a_red_button(self):
        response = self.client.get(_url("remove_detail", self.group.pk))
        body = response.content.decode()
        # the admin theme's danger button, or unfold's red one without the theme
        self.assertTrue("el-btn-danger" in body or "bg-red-600" in body)
        self.assertEqual(CALLS, [])

    def test_confirmation_needs_the_action_permission(self):
        staff = _user("staff", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="view_group"))
        self.client.force_login(staff)
        self.assertEqual(self.client.get(_url("touch_detail", self.group.pk)).status_code, 403)
        self.assertEqual(CALLS, [])

    def test_anonymous_get_goes_to_login(self):
        self.client.logout()
        response = self.client.get(_url("touch_list"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(CALLS, [])

    def test_change_form_of_another_admin_site_lists_the_detail_actions(self):
        # The action URLs are reversed in the admin's own site namespace, not in "admin".
        response = self.client.get(_url("change", self.group.pk))
        self.assertContains(response, _url("touch_detail", self.group.pk))
        self.assertEqual(CALLS, [])

    def test_hidden_action_asks_on_get_and_runs_on_post(self):
        # actions_hidden URLs are built by SuperAppModelAdmin, not unfold: the guard must cover them too.
        response = self.client.get(_url("touch_hidden", self.group.pk))
        self.assertContains(response, "data-action-confirm")
        self.assertEqual(CALLS, [])
        self.assertEqual(self.client.post(_url("touch_hidden", self.group.pk)).content, b"done")
        self.assertEqual(CALLS, [f"hidden:{self.group.pk}"])


@override_settings(ROOT_URLCONF=URLS)
class HiddenActionTests(TestCase):
    """actions_hidden: URL-only detail actions (the URLs failed to build before, with a TypeError)."""

    def test_hidden_action_runs_on_get_while_the_guard_is_off(self):
        group = Group.objects.create(name="Editors")
        admin = type("Unguarded", (GroupActionsAdmin,), {"post_only_actions": False})(Group, test_site)
        [url] = [url for url in admin.get_urls() if url.name == "auth_group_touch_hidden"]
        self.assertEqual(str(url.pattern), "<path:object_id>/touch-hidden/")
        request = RequestFactory().get("/")
        request.user = _user("hidden-boss", is_staff=True, is_superuser=True)
        CALLS.clear()
        response = url.callback(request, object_id=str(group.pk))
        self.assertEqual(response.content, b"done")
        self.assertEqual(CALLS, [f"hidden:{group.pk}"])

    def test_hidden_action_needs_a_staff_login(self):
        group = Group.objects.create(name="Editors")
        CALLS.clear()
        response = self.client.post(_url("touch_hidden", group.pk))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(CALLS, [])


@contextmanager
def _without_unfold_method(name):
    """unfold renames one of its private methods: gone for the guard, while unfold's own get_urls still builds the
    action URLs (with the method under its new name)."""
    owner = next(cls for cls in GroupActionsAdmin.__mro__ if name in cls.__dict__)
    original = owner.__dict__[name]
    unfold_get_urls = UnfoldModelAdmin.get_urls

    def get_urls(admin):
        setattr(owner, name, original)
        try:
            return unfold_get_urls(admin)
        finally:
            delattr(owner, name)

    delattr(owner, name)
    try:
        with mock.patch.object(UnfoldModelAdmin, "get_urls", get_urls):
            yield
    finally:
        setattr(owner, name, original)


@contextmanager
def _unfold_wrapper_changed():
    """unfold builds its action URLs with a wrapper the guard doesn't recognise (no __wrapped__)."""
    original = UnfoldModelAdmin.get_urls

    def rewrapped(callback):
        return lambda *args, **kwargs: callback(*args, **kwargs)

    def get_urls(admin):
        return [
            URLPattern(url.pattern, rewrapped(url.callback), url.default_args, url.name)
            if isinstance(url, URLPattern)
            else url
            for url in original(admin)
        ]

    with mock.patch.object(UnfoldModelAdmin, "get_urls", get_urls):
        yield


class FailClosedTests(SimpleTestCase):
    """When unfold changes what the guard relies on, the admin refuses to build its URLs (L28)."""

    def _admin(self, post_only=True):
        return type("Probe", (GroupActionsAdmin,), {"post_only_actions": post_only})(Group, test_site)

    def _site(self, admin_class):
        site = AdminSite(name="fail_closed_test")
        site.register(Group, admin_class)
        return site

    def test_works_on_the_supported_unfold(self):
        self.assertEqual(self._admin().post_only_action_problems(), [])
        self.assertEqual(post_only_action_errors([test_site]), [])

    def test_missing_private_method_fails_closed(self):
        admin = self._admin()
        with _without_unfold_method("_get_base_actions_detail"):
            with self.assertRaisesMessage(ImproperlyConfigured, "_get_base_actions_detail"):
                admin.get_urls()
            errors = post_only_action_errors([self._site(type(admin))])
        self.assertEqual([error.id for error in errors], ["admin_portal.E001"])
        self.assertIn("_get_base_actions_detail", errors[0].msg)

    def test_missing_permission_filter_fails_closed(self):
        with _without_unfold_method("_filter_unfold_actions_by_permissions"):
            with self.assertRaisesMessage(ImproperlyConfigured, "_filter_unfold_actions_by_permissions"):
                self._admin().get_urls()

    def test_unrecognised_wrapper_fails_closed(self):
        admin = self._admin()
        with _unfold_wrapper_changed():
            with self.assertRaises(ImproperlyConfigured) as raised:
                admin.get_urls()
            errors = post_only_action_errors([self._site(type(admin))])
        for name in ("auth_group_touch_list", "auth_group_touch_detail", "auth_group_remove_detail"):
            self.assertIn(name, str(raised.exception))
        self.assertEqual([error.id for error in errors], ["admin_portal.E001"])

    def test_nothing_is_checked_while_the_guard_is_off(self):
        admin = self._admin(post_only=False)
        with _without_unfold_method("_get_base_actions_detail"), _unfold_wrapper_changed():
            self.assertTrue(admin.get_urls())
            self.assertEqual(admin.post_only_action_problems(), [])
            self.assertEqual(post_only_action_errors([self._site(type(admin))]), [])

    def test_the_check_is_registered(self):
        from django.core.checks import registry

        from ..checks import check_post_only_actions

        self.assertIn(check_post_only_actions, registry.registry.get_checks())
