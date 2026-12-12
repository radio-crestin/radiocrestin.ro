"""``Authorization: Token ...`` (middleware.py): only a token a backend knows makes the request its account's, and only
then do the session's checks (the second-factor hold, the session limits, the directory recheck) stand aside. A header
alone never runs the request as the session's account: with a token no backend knows, it goes on as nobody."""

import asyncio
import time
from unittest import mock

from django.contrib.auth import SESSION_KEY
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from ..directory import live
from ..middleware import DirectoryCheckMiddleware, TokenAuthenticationMiddleware, is_token_request
from ..second_factor import SETUP_SESSION_KEY
from ..sessions import STARTED_SESSION_KEY
from .helpers import make_user, save_session, second_factor_required, sign_in
from .test_directory_switch import WITH_TOKENS

ADMIN_INDEX = "admin:index"
BOGUS = {"HTTP_AUTHORIZATION": "Token not-a-token-any-backend-knows"}


@override_settings(AUTHENTICATION_BACKENDS=WITH_TOKENS)
@second_factor_required  # radiocrestin.ro, for upstream: a held session needs the second factor required
class BogusHeaderOnASessionTests(TestCase):
    def setUp(self):
        self.user = make_user()
        sign_in(self.client, self.user)  # the password only: held on the second-factor setup
        self.assertTrue(self.client.session[SETUP_SESSION_KEY])

    def test_a_held_session_doesnt_open_the_admin_with_a_bogus_token(self):
        response = self.client.get(reverse(ADMIN_INDEX), **BOGUS)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_nor_post_to_it(self):
        response = self.client.post(reverse("admin:authentication_user_changelist"), {}, **BOGUS)
        self.assertIn(response.status_code, (302, 403))
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_the_session_stays_held_for_the_next_request(self):
        self.client.get(reverse(ADMIN_INDEX), **BOGUS)
        response = self.client.get(reverse(ADMIN_INDEX))
        self.assertRedirects(response, reverse("mfa_index"), fetch_redirect_response=False)

    @override_settings(SUPERAPP_SESSION_ABSOLUTE_SECONDS=3600)
    def test_a_session_past_its_limit_ends_with_a_bogus_token_too(self):
        session = self.client.session
        session[SETUP_SESSION_KEY] = "done"
        session[STARTED_SESSION_KEY] = int(time.time()) - 7200
        save_session(self.client, session)
        response = self.client.get(reverse(ADMIN_INDEX), **BOGUS)
        self.assertFalse(response.wsgi_request.user.is_authenticated)  # not the session's account, not kept alive
        response = self.client.get(reverse(ADMIN_INDEX))
        self.assertFalse(response.wsgi_request.user.is_authenticated)
        self.assertNotIn(SESSION_KEY, self.client.session)  # the limit ended it


@override_settings(AUTHENTICATION_BACKENDS=WITH_TOKENS)
class TokenTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.other = make_user("other@example.com")

    def through(self, header, session_user=None):
        """TokenAuthenticationMiddleware over a view: the view's (user, async user, token request?)."""
        seen = {}

        def view(request):
            seen["user"] = request.user
            seen["auser"] = asyncio.run(request.auser())
            seen["token"] = is_token_request(request)
            return HttpResponse("ok")

        request = RequestFactory().get("/api/", HTTP_AUTHORIZATION=header)
        request.user = session_user or AnonymousUser()

        async def session_auser():
            return request.user if session_user is None else session_user

        request.auser = session_auser
        response = TokenAuthenticationMiddleware(view)(request)
        return response, seen

    def test_a_token_a_backend_knows_is_its_accounts_request(self):
        response, seen = self.through(f"Token {self.user.email}", session_user=self.other)
        self.assertEqual(response.status_code, 200)
        self.assertEqual((seen["user"], seen["auser"], seen["token"]), (self.user, self.user, True))

    def test_a_token_no_backend_knows_goes_on_as_nobody(self):
        response, seen = self.through("Token nobody@example.com", session_user=self.other)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(seen["user"].is_authenticated)
        self.assertFalse(seen["auser"].is_authenticated)
        self.assertFalse(seen["token"])

    def test_the_header_alone_is_no_token_request(self):
        request = RequestFactory().get("/api/", **BOGUS)
        self.assertFalse(is_token_request(request))

    def test_a_known_token_opens_the_admin_without_a_session(self):
        response = self.client.get(reverse(ADMIN_INDEX), HTTP_AUTHORIZATION=f"Token {self.user.email}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.wsgi_request.user, self.user)


class DirectoryRecheckTests(TestCase):
    def test_a_bogus_header_doesnt_skip_a_directory_accounts_recheck(self):
        user = make_user("jane@example.org")
        user.source = "directory"
        request = RequestFactory().get("/admin/", **BOGUS)
        request.user = user
        refused = HttpResponse("signed out", status=302)
        with mock.patch.object(live, "recheck", return_value=refused) as recheck:
            response = DirectoryCheckMiddleware(lambda request: HttpResponse("ok"))(request)
        recheck.assert_called_once_with(request)
        self.assertIs(response, refused)
