"""Directory sign-in is off unless the project turns it on (SUPERAPP_DIRECTORY_SIGN_IN, settings.py): off, no admin,
no sidebar item, no directory asked and no directory account signed in, whatever the way, while a connection row
keeps its data and the system check says it is unused; on, all of them are there. Turning it off signs out every
directory account at its next request and refuses its API tokens, audited like a connection turned off."""

import json
import os
import time
import unittest
from unittest import mock

from allauth.account.internal.flows.login import perform_login
from allauth.account.models import Login
from django.conf import settings
from django.contrib.auth import SESSION_KEY, authenticate, get_user_model, login
from django.contrib.auth.backends import BaseBackend
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core import mail
from django.core.cache import cache
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .. import audit, roles
from ..checks import check_directory_sign_in
from ..directory import live
from ..middleware import DirectoryCheckMiddleware, TokenAuthenticationMiddleware
from ..models import DirectoryConnection, User
from ..settings import DIRECTORY_BACKEND, DIRECTORY_MIDDLEWARE, DIRECTORY_SIGN_IN, extend_superapp_settings
from .fake_directory import ADMINS, FakeDirectory, connection_row, guid
from .helpers import confirm_second_factor, directory_sign_in_on, make_user, save_session

ROLES = [{"key": "member", "name": "Member", "permissions": [], "staff": False},
         {"key": "admin", "name": "Administrator", "permissions": ["authentication.*"]}]  # fmt: skip
OFF = {DIRECTORY_SIGN_IN: False}
CHANGELIST = "admin:authentication_directoryconnection_changelist"
HOLD = "superapp.apps.authentication.middleware.SecondFactorSetupMiddleware"
ALLAUTH_BACKEND = "allauth.account.auth_backends.AuthenticationBackend"
OFF_IN_SESSION = (audit.DENIED, {"reason": "off", "purpose": "session"})  # as a recheck of a connection turned off


def project_settings(**own):
    """What the app's settings make of a project's settings (``own``)."""
    found = {"INSTALLED_APPS": [], "MIDDLEWARE": [], **own}
    extend_superapp_settings(found)
    return found


def directory_checks(record) -> list[tuple]:
    """The ``auth.directory_check`` events of a mocked ``audit.record``: (actor, result, details)."""
    return [
        (call.kwargs["actor"], call.kwargs["result"], call.kwargs["details"])
        for call in record.call_args_list
        if call.args == ("auth.directory_check",)
    ]


class SettingsTests(SimpleTestCase):
    def assert_installed(self, found):
        # Either way: off, the backend asks no directory and the middleware ends directory accounts' sessions.
        self.assertEqual(found["AUTHENTICATION_BACKENDS"][0], DIRECTORY_BACKEND)
        middleware = found["MIDDLEWARE"]
        self.assertEqual(middleware.index(DIRECTORY_MIDDLEWARE), middleware.index(HOLD) + 1)

    def test_off_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(DIRECTORY_SIGN_IN, None)
            found = project_settings()
        self.assertIs(found[DIRECTORY_SIGN_IN], False)
        self.assert_installed(found)

    def test_the_environment_turns_it_on(self):
        for value in ("true", "1", "yes", "on", "True"):
            with self.subTest(value), mock.patch.dict(os.environ, {DIRECTORY_SIGN_IN: value}):
                found = project_settings()
                self.assertIs(found[DIRECTORY_SIGN_IN], True)
                self.assert_installed(found)
        with mock.patch.dict(os.environ, {DIRECTORY_SIGN_IN: "false"}):
            self.assertIs(project_settings()[DIRECTORY_SIGN_IN], False)

    def test_the_projects_own_setting_wins(self):
        with mock.patch.dict(os.environ, {DIRECTORY_SIGN_IN: "true"}):
            self.assertIs(project_settings(**{DIRECTORY_SIGN_IN: False})[DIRECTORY_SIGN_IN], False)
        self.assertIs(project_settings(**{DIRECTORY_SIGN_IN: True})[DIRECTORY_SIGN_IN], True)


class SwitchTests(TestCase):
    def setUp(self):
        cache.clear()
        self.directory = FakeDirectory().__enter__()
        self.addCleanup(self.directory.__exit__)
        self.row = connection_row()
        self.directory.add_user("jane@example.org", "jane-secret", groups=[ADMINS], object_guid=guid(7))
        self.root = make_user("root@example.com", is_superuser=True)
        self.client.force_login(self.root)
        confirm_second_factor(self.client, self.root)

    def sign_in(self):
        return authenticate(RequestFactory().post("/accounts/login/"), email="jane@example.org", password="jane-secret")


@override_settings(SUPERAPP_ROLES=ROLES, **OFF)
class OffTests(SwitchTests):
    def test_no_admin_and_no_sidebar_item_but_the_row_stays(self):
        for url in (reverse(CHANGELIST), reverse("admin:authentication_directoryconnection_add"),
                    reverse("admin:authentication_directoryconnection_change", args=[self.row.pk]),
                    reverse("admin:authentication_directoryconnection_test", args=[self.row.pk])):  # fmt: skip
            with self.subTest(url):
                self.assertEqual(self.client.get(url).status_code, 404)
        index = self.client.get(reverse("admin:index"))
        self.assertNotContains(index, reverse(CHANGELIST))
        self.assertTrue(DirectoryConnection.objects.filter(pk=self.row.pk, enabled=True).exists())

    def test_no_directory_is_asked(self):
        self.assertIsNone(self.sign_in())
        self.assertEqual(self.directory.calls, 0)

    def test_a_directory_account_cant_sign_in_another_way(self):
        with self.settings(**directory_sign_in_on()):
            user = self.sign_in()
        request = RequestFactory().get("/")
        request.session = self.client.session
        self.assertIn("Directory sign-in is off", live.login_refusal(request, user))

    def test_the_check_names_an_enabled_connection(self):
        found = check_directory_sign_in(databases=["default"])
        self.assertEqual([problem.id for problem in found], ["authentication.W030"])
        self.assertEqual(check_directory_sign_in(databases=None), [])  # only with the database checks
        DirectoryConnection.objects.update(enabled=False)
        self.assertEqual(check_directory_sign_in(databases=["default"]), [])


@override_settings(SUPERAPP_ROLES=ROLES, **directory_sign_in_on())
class OnTests(SwitchTests):
    def setUp(self):
        roles.sync()
        super().setUp()

    def test_the_admin_and_its_sidebar_item(self):
        self.assertEqual(self.client.get(reverse(CHANGELIST)).status_code, 200)
        test = reverse("admin:authentication_directoryconnection_test", args=[self.row.pk])
        self.assertEqual(self.client.get(test).status_code, 200)
        self.assertContains(self.client.get(reverse("admin:index")), reverse(CHANGELIST))

    def test_the_directory_signs_in(self):
        user = self.sign_in()
        self.assertEqual((user.email, user.source), ("jane@example.org", "directory"))
        self.assertGreater(self.directory.calls, 0)

    def test_the_check_is_quiet(self):
        self.assertEqual(check_directory_sign_in(databases=["default"]), [])


@override_settings(SUPERAPP_ROLES=ROLES, **directory_sign_in_on())
class TurnedOffTests(TestCase):
    """Directory accounts signed in while it was on, after the project turns it off."""

    def setUp(self):
        cache.clear()
        roles.sync()
        self.directory = FakeDirectory().__enter__()
        self.addCleanup(self.directory.__exit__)
        self.row = connection_row()
        self.directory.add_user("jane@example.org", "jane-secret", groups=[ADMINS], object_guid=guid(7))
        self.jane = authenticate(RequestFactory().post("/"), email="jane@example.org", password="jane-secret")

    def sign_in_jane(self, backend=DIRECTORY_BACKEND):
        """Jane signed in a moment ago, so no recheck of hers is due."""
        self.client.force_login(self.jane, backend=backend)
        confirm_second_factor(self.client, self.jane)
        session = self.client.session
        session[live.CHECKED_AT] = time.time()
        save_session(self.client, session)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)

    def test_the_next_request_signs_a_directory_account_out(self):
        # The directory password, or a passkey or a code by email (allauth's backend).
        for backend in (DIRECTORY_BACKEND, ALLAUTH_BACKEND):
            with self.subTest(backend):
                self.sign_in_jane(backend)
                asked = self.directory.calls
                # A "can't be asked" kept from before would keep a session if it were read first.
                cache.set(live.DOWN, {"reason": "unreachable", "version": live._version()}, live.RETRY)
                with self.settings(**OFF), mock.patch.object(audit, "record") as record:
                    page = self.client.get(reverse("admin:index"))
                    self.assertEqual(page["Location"], reverse("account_login"))
                    self.assertNotIn(SESSION_KEY, self.client.session)
                    after = self.client.get(reverse("account_login"))
                    self.assertContains(after, "Directory sign-in is off")
                self.assertEqual(directory_checks(record), [(self.jane, *OFF_IN_SESSION)])
                self.assertEqual(self.directory.calls, asked)  # no directory asked
                # Back on, the session stays ended.
                self.assertNotEqual(self.client.get(reverse("admin:index")).status_code, 200)

    def test_audited_like_a_connection_turned_off(self):
        self.sign_in_jane()
        self.row.enabled = False
        self.row.save()
        session = self.client.session
        session[live.CHECKED_AT] = time.time() - live.RECHECK - 1
        save_session(self.client, session)
        with mock.patch.object(audit, "record") as connection_off:
            self.client.get(reverse("admin:index"))
        self.row.enabled = True
        self.row.save()
        self.sign_in_jane()
        with self.settings(**OFF), mock.patch.object(audit, "record") as sign_in_off:
            self.client.get(reverse("admin:index"))
        self.assertEqual(len(directory_checks(connection_off)), 1)
        self.assertEqual(directory_checks(sign_in_off), directory_checks(connection_off))

    def test_htmx_requests_are_sent_to_the_sign_in_page(self):
        self.sign_in_jane()
        with self.settings(**OFF):
            page = self.client.get(reverse("admin:index"), headers={"HX-Request": "true"})
        self.assertEqual(page["HX-Redirect"], reverse("account_login"))
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_a_local_account_is_unaffected(self):
        root = make_user("root@example.com", is_superuser=True)
        self.client.force_login(root)
        confirm_second_factor(self.client, root)
        with self.settings(**OFF), mock.patch.object(audit, "record") as record:
            self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)
            self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)
        self.assertEqual(self.client.session[SESSION_KEY], str(root.pk))
        self.assertEqual(directory_checks(record), [])


@override_settings(SUPERAPP_ROLES=ROLES, **OFF)
class NoWayInWhileOffTests(TestCase):
    """A directory account can't sign in by any way while directory sign-in is off."""

    def setUp(self):
        cache.clear()
        self.directory = FakeDirectory().__enter__()
        self.addCleanup(self.directory.__exit__)
        connection_row()
        self.directory.add_user("jane@example.org", "jane-secret", groups=[ADMINS], object_guid=guid(7))
        with self.settings(**directory_sign_in_on()):
            self.jane = authenticate(RequestFactory().post("/"), email="jane@example.org", password="jane-secret")

    def request(self):
        request = RequestFactory().get("/")
        request.session = self.client.session
        request.user = AnonymousUser()
        request._messages = FallbackStorage(request)
        return request

    def test_not_with_the_directory_password_nor_a_password_stored_here(self):
        User.objects.filter(pk=self.jane.pk).update(password=make_password("stored-secret"))
        asked = self.directory.calls
        for password in ("jane-secret", "stored-secret"):
            with self.subTest(password):
                self.client.post(reverse("account_login"), {"login": "jane@example.org", "password": password})
                self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertEqual(self.directory.calls, asked)  # no directory asked

    # radiocrestin.ro, for upstream: allauth adds the code's pages only where the project turns sign-in by code on.
    @unittest.skipUnless(settings.ACCOUNT_LOGIN_BY_CODE_ENABLED, "sign-in by code is off in this project")
    @override_settings(ACCOUNT_FORMS={})  # allauth's forms: no captcha to answer
    @mock.patch("allauth.account.adapter.DefaultAccountAdapter.generate_login_code", return_value="JANE42")
    def test_not_with_a_code_by_email(self, _code):
        self.client.post(reverse("account_request_login_code"), {"email": "jane@example.org"})
        self.assertIn("JANE42", mail.outbox[-1].body)
        with mock.patch.object(audit, "record") as record:
            page = self.client.post(reverse("account_confirm_login_code"), {"code": "JANE42"})
        self.assertEqual(page["Location"], reverse("account_login"))
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertEqual(directory_checks(record), [(self.jane, audit.DENIED, {"reason": "off", "purpose": "sign_in"})])

    def test_not_with_a_passkey_or_a_social_account(self):
        # Both end in allauth's perform_login, as the code by email does.
        request = self.request()
        page = perform_login(request, Login(user=self.jane, email_verification="none"))
        self.assertEqual(page["Location"], reverse("account_login"))
        self.assertFalse(request.user.is_authenticated)
        self.assertNotIn(SESSION_KEY, request.session)

    def test_not_by_a_login_of_its_own_either(self):
        # A view that signs an account in directly, past allauth: the session ends once the request is done.
        def view(request):
            login(request, self.jane, backend=DIRECTORY_BACKEND)
            return HttpResponse("signed in")

        request = self.request()
        with mock.patch.object(audit, "record") as record:
            DirectoryCheckMiddleware(view)(request)
        self.assertFalse(request.user.is_authenticated)
        self.assertNotIn(SESSION_KEY, request.session)
        self.assertEqual(directory_checks(record), [(self.jane, *OFF_IN_SESSION)])

    def test_an_api_tokens_account_has_no_session_to_end(self):
        request = self.request()
        request.user = self.jane  # as TokenAuthenticationMiddleware sets it
        live.finish(request)
        self.assertEqual(request.user, self.jane)


class TokenBackend(BaseBackend):
    """A project's API token backend, as TokenAuthenticationMiddleware asks it: ``Token <email>``."""

    def authenticate(self, request, token=None, **kwargs):
        if not token:
            return None
        return get_user_model()._default_manager.filter(email=token.removeprefix("Token ")).first()


WITH_TOKENS = [*settings.AUTHENTICATION_BACKENDS, f"{__name__}.TokenBackend"]


@override_settings(SUPERAPP_ROLES=ROLES, AUTHENTICATION_BACKENDS=WITH_TOKENS, **directory_sign_in_on())
class TokenTests(TestCase):
    """A directory account's API token answers to the directory as its sessions do."""

    def setUp(self):
        cache.clear()
        self.directory = FakeDirectory().__enter__()
        self.addCleanup(self.directory.__exit__)
        connection_row()
        self.jane_dn = self.directory.add_user("jane@example.org", "jane-secret", groups=[ADMINS], object_guid=guid(7))
        self.jane = authenticate(RequestFactory().post("/"), email="jane@example.org", password="jane-secret")

    def call(self, email="jane@example.org"):
        """The middleware over a view: (response, the view's user or None when it wasn't reached)."""
        seen = []

        def view(request):
            seen.append(request.user)
            return HttpResponse("ok")

        request = RequestFactory().get("/api/", HTTP_AUTHORIZATION=f"Token {email}")
        request.user = AnonymousUser()
        response = TokenAuthenticationMiddleware(view)(request)
        return response, (seen[0] if seen else None)

    def assert_refused(self, response, user, why):
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["WWW-Authenticate"], "Token")
        self.assertIn(why, json.loads(response.content)["detail"])
        self.assertIsNone(user)

    def test_asked_at_most_every_5_minutes(self):
        response, user = self.call()
        self.assertEqual((response.status_code, user), (200, self.jane))
        asked = self.directory.calls
        self.assertEqual(self.call()[0].status_code, 200)
        self.assertEqual(self.directory.calls, asked)  # the "ok" is kept
        cache.delete(live.TOKEN_CHECKED % self.jane.pk)  # 5 minutes later
        self.directory.change(self.jane_dn, userAccountControl="514")
        with mock.patch.object(audit, "record") as record:
            self.assert_refused(*self.call(), "no longer lets")
            self.assert_refused(*self.call(), "no longer lets")  # kept: asked once
        self.assertEqual([details for _actor, _result, details in directory_checks(record)],
                         [{"reason": "disabled", "purpose": "token"}])  # fmt: skip

    def busy(self):
        """Another token request of Jane's asks the directory now."""
        cache.add(live.TOKEN_CHECKING % self.jane.pk, 1, live.CHECKING_SECONDS)

    def due(self):
        """Jane's 5 minutes are over: the directory is to be asked again."""
        cache.delete(live.TOKEN_CHECKED % self.jane.pk)

    def refuse_jane(self):
        self.directory.change(self.jane_dn, userAccountControl="514")
        self.assert_refused(*self.call(), "no longer lets")
        self.due()

    def test_a_directory_that_cannot_be_asked_keeps_it_working(self):
        self.directory.down = True
        response, user = self.call()
        self.assertEqual((response.status_code, user), (200, self.jane))

    def test_a_directory_that_cannot_be_asked_keeps_a_last_no(self):
        self.refuse_jane()
        self.directory.down = True
        self.assert_refused(*self.call(), "no longer lets")

    def test_while_another_request_asks_with_no_answer_yet_try_again(self):
        self.busy()
        asked = self.directory.calls
        with mock.patch.object(audit, "record") as record:
            response, user = self.call()
        self.assertEqual((response.status_code, response["Retry-After"], user), (503, "1", None))
        self.assertIn("Try again in a moment", json.loads(response.content)["detail"])
        self.assertEqual(self.directory.calls, asked)
        record.assert_not_called()

    def test_while_another_request_asks_a_last_ok_stands(self):
        self.assertEqual(self.call()[0].status_code, 200)
        self.due()
        self.busy()
        asked = self.directory.calls
        response, user = self.call()
        self.assertEqual((response.status_code, user), (200, self.jane))
        self.assertEqual(self.directory.calls, asked)

    def test_while_another_request_asks_a_last_no_stands(self):
        self.refuse_jane()
        self.busy()
        asked = self.directory.calls
        self.assert_refused(*self.call(), "no longer lets")
        self.assertEqual(self.directory.calls, asked)

    def test_a_session_check_doesnt_decide_for_tokens(self):
        cache.add(live.CHECKING % self.jane.pk, 1, live.CHECKING_SECONDS)  # one of Jane's sessions asks now
        asked = self.directory.calls
        response, user = self.call()
        self.assertEqual((response.status_code, user), (200, self.jane))
        self.assertGreater(self.directory.calls, asked)  # asked under the tokens' own lock

    def test_refused_while_off_even_right_after_an_ok(self):
        self.assertEqual(self.call()[0].status_code, 200)
        asked = self.directory.calls
        with self.settings(**OFF), mock.patch.object(audit, "record") as record:
            self.assert_refused(*self.call(), "Directory sign-in is off")
            self.assert_refused(*self.call(), "Directory sign-in is off")
        self.assertEqual(directory_checks(record), [(self.jane, audit.DENIED, {"reason": "off", "purpose": "token"})])
        self.assertEqual(self.directory.calls, asked)  # no directory asked

    def test_a_local_accounts_token_is_unaffected(self):
        local = make_user("local@example.com")
        with self.settings(**OFF), mock.patch.object(audit, "record") as record:
            response, user = self.call("local@example.com")
        self.assertEqual((response.status_code, user), (200, local))
        self.assertEqual(directory_checks(record), [])
