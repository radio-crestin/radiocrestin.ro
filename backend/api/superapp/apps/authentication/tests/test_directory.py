"""Directory sign-in against an in-memory directory (fake_directory.py)."""

import datetime as dt
import time
from unittest import mock

from allauth.mfa.models import Authenticator
from django.contrib.auth import authenticate
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .. import roles
from ..directory import backend, client, live
from ..directory.config import config_of, problems
from ..directory.standing import standing
from ..directory.state import account_state, display_id, filetime, object_id
from ..models import DirectoryConnection, User
from .fake_directory import ADMINS, GROUPS, OTHERS, STAFF, USERS, FakeDirectory, connection_row, guid
from .helpers import PASSWORD, add_passkey_row, confirm_second_factor, directory_sign_in_on, make_user, save_session

ROLES = [
    {"key": "member", "name": "Member", "permissions": [], "staff": False},
    {"key": "editor", "name": "Editor", "permissions": ["authentication.view_user"]},
    {"key": "admin", "name": "Administrator", "permissions": ["authentication.*"]},
]
SETTINGS = {
    "SUPERAPP_ROLES": ROLES,
    "SUPERAPP_DIRECTORY_BIND_PASSWORD": "",
    "SUPERAPP_DIRECTORY_ALLOW_PLAIN": False,
    **directory_sign_in_on(),
}


class StateRuleTests(SimpleTestCase):
    NOW = dt.datetime(2026, 6, 1, tzinfo=dt.UTC)

    def state(self, uac="512", computed="0", expires="0"):
        attrs = {"userAccountControl": [uac], "msDS-User-Account-Control-Computed": [computed]}
        if expires is not None:
            attrs["accountExpires"] = [expires]
        return account_state(attrs, self.NOW)

    def test_account_state(self):
        self.assertEqual(self.state(), "")
        self.assertEqual(self.state(uac="514"), "disabled")
        self.assertEqual(self.state(computed=str(0x10)), "locked")
        self.assertEqual(self.state(computed=str(0x800000)), "password_expired")
        self.assertEqual(self.state(expires=str(0x7FFFFFFFFFFFFFFF)), "")
        past = int((dt.datetime(2026, 1, 1, tzinfo=dt.UTC) - dt.datetime(1601, 1, 1, tzinfo=dt.UTC)).total_seconds())
        self.assertEqual(self.state(expires=str(past * 10_000_000)), "expired")
        self.assertEqual(self.state(expires=None), "unreadable")
        self.assertEqual(self.state(uac="not a number"), "unreadable")
        self.assertEqual(filetime(10**30).year, 9999)

    def test_object_id_and_its_display(self):
        raw = bytes(range(16))
        self.assertEqual(object_id({"objectGUID": [raw]}), raw.hex())
        self.assertEqual(
            object_id({"entryUUID": [b"00112233-4455-6677-8899-aabbccddeeff"]}), "00112233445566778899aabbccddeeff"
        )
        self.assertIsNone(object_id({"objectGUID": [b"short"]}))
        self.assertIsNone(object_id({}))
        self.assertEqual(display_id(raw.hex(), active_directory=True), "03020100-0504-0706-0809-0a0b0c0d0e0f")
        self.assertEqual(display_id(raw.hex(), active_directory=False), "00010203-0405-0607-0809-0a0b0c0d0e0f")


@override_settings(**SETTINGS)
class ConfigTests(TestCase):
    def test_problems_name_what_is_missing(self):
        row = DirectoryConnection(enabled=True, server_urls="ldap://dc1.example.org")
        found = " ".join(problems(row, mappings=[]))
        self.assertIn("in clear", found)
        self.assertIn("service account", found)
        self.assertIn("Map at least one directory group", found)
        row.start_tls = True
        self.assertNotIn("in clear", " ".join(problems(row, mappings=[])))
        with self.settings(SUPERAPP_DIRECTORY_ALLOW_PLAIN=True):
            self.assertNotIn("in clear", " ".join(problems(DirectoryConnection(enabled=True, server_urls="ldap://x"))))
        self.assertEqual(problems(DirectoryConnection(enabled=False)), [])

    def test_an_undeclared_role_is_a_problem(self):
        row = connection_row(groups=[(STAFF, "nobody")])
        self.assertIn("not declared", " ".join(problems(row, mappings=list(row.groups.all()))))

    def test_the_environment_password_wins(self):
        row = connection_row()
        with self.settings(SUPERAPP_DIRECTORY_BIND_PASSWORD="from-env"):
            self.assertEqual(config_of(row).bind_password, "from-env")


@override_settings(**SETTINGS)
class DirectorySignInTests(TestCase):
    def setUp(self):
        cache.clear()
        self.directory = FakeDirectory().__enter__()
        self.addCleanup(self.directory.__exit__)
        self.row = connection_row()
        self.jane = self.directory.add_user("jane@example.org", "jane-secret", groups=[STAFF], object_guid=guid(7))

    def sign_in(self, email="jane@example.org", password="jane-secret"):
        request = RequestFactory().post("/accounts/login/")
        return authenticate(request, email=email, password=password)

    def test_off_means_no_directory_is_asked(self):
        self.row.enabled = False
        self.row.save()
        self.assertIsNone(self.sign_in())
        DirectoryConnection.objects.all().delete()
        self.assertIsNone(self.sign_in())
        self.assertEqual(self.directory.calls, 0)

    def test_the_first_sign_in_makes_the_account(self):
        user = self.sign_in()
        self.assertIsNotNone(user)
        self.assertEqual((user.source, user.role, user.first_name), ("directory", "member", "Jane"))
        self.assertEqual(user.directory_object_id, guid(7).hex())
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff)  # the member role is not staff
        self.assertEqual(self.sign_in().pk, user.pk)  # the same account next time

    def test_the_highest_mapped_role_wins(self):
        self.directory.change(self.jane, memberOf=STAFF.encode())
        self.directory.server.dit[self.jane]["memberOf"] = [STAFF.encode(), ADMINS.encode()]
        user = self.sign_in()
        self.assertEqual(user.role, "admin")
        self.assertTrue(user.is_staff)

    def test_refusals(self):
        self.assertIsNone(self.sign_in(password="wrong"))
        self.assertIsNone(self.sign_in(password=""))
        self.assertIsNone(self.sign_in(email="nobody@example.org"))
        self.directory.add_user("other@example.org", "other-secret", groups=[OTHERS])
        self.assertIsNone(self.sign_in("other@example.org", "other-secret"))  # no mapped group
        self.directory.change(self.jane, userAccountControl="514")
        self.assertIsNone(self.sign_in())  # disabled in the directory
        self.assertFalse(User.objects.filter(email__in=["jane@example.org", "other@example.org"]).exists())

    def test_a_local_account_never_reaches_the_directory(self):
        make_user("jane@example.org")
        self.assertIsNone(self.sign_in())
        self.assertEqual(self.directory.calls, 0)
        self.assertIsNotNone(self.sign_in(password=PASSWORD))  # its own password still works

    def test_another_directory_object_with_the_same_email_is_refused(self):
        user = self.sign_in()
        self.directory.change(self.jane, objectGUID=guid(9))
        self.assertIsNone(self.sign_in())
        user.refresh_from_db()
        self.assertEqual(user.directory_object_id, guid(7).hex())

    def test_a_directory_account_has_no_local_password_and_is_never_superuser(self):
        user = self.sign_in()
        user.set_password("a-local-password")
        user.is_superuser = True
        user.save()
        user.refresh_from_db()
        self.assertFalse(user.check_password("a-local-password"))
        self.assertFalse(user.is_superuser)

    def test_a_directory_that_cannot_be_reached_is_a_failed_sign_in(self):
        self.directory.down = True
        self.assertIsNone(self.sign_in())
        page = self.client.post(reverse("account_login"), {"login": "jane@example.org", "password": "jane-secret"})
        self.assertEqual(page.status_code, 200)  # the form again, never a 500

    def test_signing_in_on_the_sign_in_page(self):
        page = self.client.post(reverse("account_login"), {"login": "jane@example.org", "password": "jane-secret"})
        self.assertEqual(page.status_code, 302)
        user = User.objects.get(email="jane@example.org")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertIsInstance(self.client.session[live.CHECKED_AT], float)

    def test_groupofnames_directories_use_member(self):
        self.row.kind = DirectoryConnection.KIND_GROUP_OF_NAMES
        self.row.save()
        self.assertEqual(self.sign_in().role, "member")

    def test_failed_local_sign_ins_take_as_long_as_directory_ones(self):
        make_user("local@example.org")
        backend._TIMES.clear()
        backend._TIMES.extend([2.0, 2.0, 2.0])
        with mock.patch("superapp.apps.authentication.directory.backend.time.sleep") as sleep:
            self.assertIsNone(self.sign_in("local@example.org", "wrong"))
        self.assertGreater(sleep.call_args.args[0], 1.0)  # up to the directory's time (hashing took some of it)
        self.row.enabled = False
        self.row.save()
        with mock.patch("superapp.apps.authentication.directory.backend.time.sleep") as sleep:
            self.sign_in("local@example.org", "wrong")
        sleep.assert_not_called()


class NestedGroupFilterTests(SimpleTestCase):
    def test_active_directory_asks_for_nested_membership(self):
        searches = []

        class Recorder:
            result = {"result": 0}
            response = []

            def search(self, base, search_filter, **kwargs):
                searches.append((base, search_filter))

        config = mock.Mock(active_directory=True, nested_groups=True, group_base=GROUPS)
        client.groups_of(Recorder(), config, client.Entry(dn=f"cn=a(b),{USERS}", attrs={}))
        self.assertEqual(searches[0][1], f"(&(objectClass=group)(member:{client.IN_CHAIN}:=cn=a\\28b\\29,{USERS}))")


@override_settings(**SETTINGS)
class AfterSignInTests(TestCase):
    def setUp(self):
        cache.clear()
        self.directory = FakeDirectory().__enter__()
        self.addCleanup(self.directory.__exit__)
        connection_row()
        self.jane = self.directory.add_user("jane@example.org", "jane-secret", groups=[ADMINS], object_guid=guid(7))
        self.user = authenticate(RequestFactory().post("/"), email="jane@example.org", password="jane-secret")
        self.client.force_login(self.user, backend="superapp.apps.authentication.directory.backend.DirectoryBackend")
        confirm_second_factor(self.client, self.user)
        self.age_check(seconds_ago=0)

    def age_check(self, seconds_ago=live.RECHECK + 1):
        session = self.client.session
        session[live.CHECKED_AT] = time.time() - seconds_ago
        save_session(self.client, session)

    def test_standing(self):
        found = standing("jane@example.org")
        self.assertEqual((found.ok, found.role, found.object_id), (True, "admin", guid(7).hex()))
        self.directory.change(self.jane, **{"msDS-User-Account-Control-Computed": str(0x10)})
        self.assertEqual(standing("jane@example.org").reason, "locked")

    def test_a_no_from_the_directory_ends_the_session(self):
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)
        self.directory.change(self.jane, userAccountControl="514")
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)  # checked a moment ago
        self.age_check()
        page = self.client.get(reverse("admin:index"))
        self.assertEqual(page["Location"], reverse("account_login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_a_directory_that_cannot_be_asked_keeps_the_session(self):
        self.directory.down = True
        self.age_check()
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)

    def test_the_role_follows_the_directory(self):
        self.directory.server.dit[self.jane]["memberOf"] = [STAFF.encode()]
        self.age_check()
        self.client.get(reverse("admin:index"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, "member")

    def test_a_sign_in_without_the_password_asks_the_directory(self):
        request = RequestFactory().get("/")
        request.session = self.client.session
        self.assertIsNone(live.login_refusal(request, self.user))
        self.directory.change(self.jane, userAccountControl="514")
        self.assertIn("no longer lets", live.login_refusal(request, self.user))
        self.user.directory_object_id = ""
        self.assertIn("Sign in once", live.login_refusal(request, self.user))

    def test_forgetting_the_directory_object(self):
        add_passkey_row(self.user)
        self.assertEqual(live.forget(self.user), 1)
        self.user.refresh_from_db()
        self.assertEqual(self.user.directory_object_id, "")
        self.assertFalse(Authenticator.objects.filter(user=self.user, type=Authenticator.Type.WEBAUTHN).exists())
        self.directory.change(self.jane, objectGUID=guid(9))  # the person's new object signs in and is tied
        self.client.logout()
        self.client.post(reverse("account_login"), {"login": "jane@example.org", "password": "jane-secret"})
        self.user.refresh_from_db()
        self.assertEqual(self.user.directory_object_id, guid(9).hex())


@override_settings(**SETTINGS)
class DirectoryAdminTests(TestCase):
    def setUp(self):
        # The role groups hold what ROLES declares, also in a project whose own settings declare no roles (they
        # were synced after migrate with the project's settings, not this class's override).
        roles.sync()
        cache.clear()
        self.directory = FakeDirectory().__enter__()
        self.addCleanup(self.directory.__exit__)
        self.root = make_user("root@example.com", is_superuser=True)
        self.client.force_login(self.root)
        confirm_second_factor(self.client, self.root)

    def test_one_connection_with_a_test_button(self):
        self.assertEqual(
            self.client.get(reverse("admin:authentication_directoryconnection_changelist")).status_code, 200
        )
        self.assertEqual(self.client.get(reverse("admin:authentication_directoryconnection_add")).status_code, 200)
        row = connection_row()
        self.assertEqual(self.client.get(reverse("admin:authentication_directoryconnection_add")).status_code, 403)
        page = self.client.get(reverse("admin:authentication_directoryconnection_change", args=[row.pk]))
        self.assertContains(page, reverse("admin:authentication_directoryconnection_test", args=[row.pk]))

    def test_the_connection_test(self):
        row = connection_row()
        self.directory.add_user("jane@example.org", "jane-secret", groups=[ADMINS])
        url = reverse("admin:authentication_directoryconnection_test", args=[row.pk])
        page = self.client.post(url, {"email": "jane@example.org"})
        self.assertEqual(page.status_code, 200)
        self.assertEqual(
            [step.key for step in page.context["steps"]], ["settings", "connect", "user", "state", "groups", "result"]
        )
        self.assertTrue(page.context["passed"])
        self.assertContains(page, "With the role admin.")
        self.assertNotContains(page, "svc-demo-secret")
        self.directory.down = True
        page = self.client.post(url, {"email": ""})
        self.assertFalse(page.context["passed"])

    def test_forget_directory_object_is_for_superusers(self):
        connection_row()
        self.directory.add_user("jane@example.org", "jane-secret", groups=[ADMINS], object_guid=guid(7))
        authenticate(RequestFactory().post("/"), email="jane@example.org", password="jane-secret")
        user = User.objects.get(email="jane@example.org")
        page = self.client.post(
            reverse("admin:authentication_user_changelist"),
            {"action": "forget_directory_object", "_selected_action": [user.pk]},
        )
        self.assertEqual(page.status_code, 302)
        user.refresh_from_db()
        self.assertEqual(user.directory_object_id, "")
        editor = make_user("ed@example.com", role="admin")
        self.client.force_login(editor)
        confirm_second_factor(self.client, editor)
        page = self.client.get(reverse("admin:authentication_user_changelist"))
        self.assertNotIn(
            "forget_directory_object", [name for name, _label in page.context["action_form"].fields["action"].choices]
        )

    def test_health_check(self):
        from .. import health

        if health.check is None:
            self.skipTest("the health app (superapp.apps.health) isn't installed")
        check = health.directory_finding  # (called here: the health runner's threads can't see test data)
        self.assertEqual(check().status, "skipped")
        connection_row()
        self.assertEqual(check().status, "ok")
        self.directory.down = True
        self.assertEqual(check().status, "fail")

    def test_health_check_gives_up_after_a_second_per_server(self):
        from .. import health

        if health.check is None:
            self.skipTest("the health app (superapp.apps.health) isn't installed")
        connection_row()
        DirectoryConnection.objects.update(timeout_seconds=10)
        with mock.patch.object(client, "service_connection", side_effect=client.service_connection) as connect:
            self.assertEqual(health.directory_finding().status, "ok")
        self.assertEqual(connect.call_args.args[0].timeout, health.DIRECTORY_TIMEOUT)
