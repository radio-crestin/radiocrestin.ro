"""Passkey answers: read by their shape before fido2 parses them, failed tries counted by address, stored rows that
can't answer left out. A software passkey (soft_passkey.py) answers allauth's real pages."""

import json
import tracemalloc
from unittest import mock

from allauth.account.utils import user_pk_to_url_str
from allauth.core import context
from allauth.mfa.models import Authenticator
from allauth.mfa.webauthn.internal import auth
from django.conf import settings
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from fido2.cose import ES256, RS256

from .. import audit, lockout, passkey_read, passkey_stored, passkey_tries
from ..checks import check_passkey_forms
from ..forms import LoginPasskeyForm
from .helpers import add_passkey_row, add_totp, confirm_second_factor, make_user, sign_in
from .soft_passkey import SoftPasskey, b64, js_data, used_answer

HUGE = 300_000_000  # a number where bytes belong: fido2 would make 300 MB of it
OFFERED = frozenset({ES256.ALGORITHM, RS256.ALGORITHM})


def _peak_bytes(call) -> int:
    tracemalloc.start()
    try:
        call()
    except passkey_read.UNREADABLE:
        pass
    finally:
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    return peak


def _registration(passkey: SoftPasskey) -> dict:
    options = {"creation_options": {"publicKey": {"rp": {"id": "testserver"}, "challenge": b64(b"c" * 32)}}}
    return passkey.register(options)


class AnswerShapeTests(SimpleTestCase):
    def test_a_number_where_text_belongs_is_refused_without_taking_memory(self):
        for part in ("rawId", "clientDataJSON", "authenticatorData", "signature", "userHandle"):
            answer = used_answer()
            if part == "rawId":
                answer["rawId"] = HUGE
            else:
                answer["response"][part] = HUGE
            with self.subTest(part=part):
                with self.assertRaises(TypeError):
                    passkey_read.read_use(answer)
                self.assertLess(_peak_bytes(lambda answer=answer: passkey_read.read_use(answer)), 1_000_000)

    def test_cbor_nested_deeper_than_an_answer_is_refused_by_count(self):
        answer = used_answer(extensions=b"\x81" * 600 + b"\x00")
        with self.assertRaisesMessage(ValueError, "nested deeper"):
            passkey_read.read_use(answer)

    def test_json_over_the_cap_or_nested_deep_is_refused(self):
        with self.assertRaisesMessage(ValueError, "longer than"):
            passkey_read.answer_json("[" * 20000 + "]" * 20000, "a test")
        deep = "[" * (passkey_read.PASSKEY_ANSWER_MAX // 2 - 1) + "]" * (passkey_read.PASSKEY_ANSWER_MAX // 2 - 1)
        try:  # as deep as fits under the cap: parsed, or refused when the parser runs out of calls
            parsed = passkey_read.answer_json(deep, "a test")
        except ValueError:
            return
        with self.assertRaises(TypeError):
            passkey_read.read_use(parsed)

    def test_a_missing_part_and_client_data_of_the_wrong_kind_are_unreadable(self):
        for answer in ({"id": "x"}, used_answer(client_data=b64(b'{"type": 1}')), [], "text"):
            with self.subTest(answer=answer), self.assertRaises(passkey_read.UNREADABLE):
                passkey_read.read_use(answer)

    def test_a_browsers_registration_reads_and_its_key_is_good(self):
        passkey_read.read_new(_registration(SoftPasskey()), OFFERED)

    def test_keys_the_rules_refuse(self):
        not_offered = frozenset({RS256.ALGORITHM})
        with self.assertRaisesMessage(passkey_read.KeyRefusedError, "did not offer"):
            passkey_read.read_new(_registration(SoftPasskey()), not_offered)
        with self.assertRaisesMessage(passkey_read.KeyRefusedError, "size"):
            passkey_read.read_new(_registration(SoftPasskey.rsa(1024)), OFFERED)
        mixed = SoftPasskey()
        mixed.cose_key = {**mixed.cose_key, 3: RS256.ALGORITHM}  # an EC key used as RSA
        with self.assertRaisesMessage(passkey_read.KeyRefusedError, "agree"):
            passkey_read.read_new(_registration(mixed), OFFERED)
        off_curve = SoftPasskey()
        off_curve.cose_key = {**off_curve.cose_key, -2: b"\x01" * 32}  # no point of the curve
        with self.assertRaises(passkey_read.KeyRefusedError):
            passkey_read.read_new(_registration(off_curve), OFFERED)


def _bad_row(user):
    answer = _registration(SoftPasskey())
    answer["rawId"] = HUGE  # stored before the shape was read
    return Authenticator.objects.create(
        user=user, type=Authenticator.Type.WEBAUTHN, data={"name": "Old key", "credential": answer}
    )


class StoredPasskeyTests(TestCase):
    def test_rows_that_cant_answer_are_left_out_without_taking_memory(self):
        user = make_user()
        good = SoftPasskey()
        auth.WebAuthn.add(user, "Good key", _registration(good))
        _bad_row(user)
        add_passkey_row(user)  # no stored answer at all
        with self.assertLogs("superapp.apps.authentication.passkey_stored", "WARNING"):
            self.assertEqual([key.credential_id for key in auth.get_credentials(user)], [good.credential_id])
        self.assertLess(_peak_bytes(lambda: auth.get_credentials(user)), 5_000_000)
        self.assertIsNotNone(auth.get_authenticator_by_credential_id(user, good.credential_id))

    def test_the_start_stops_when_allauth_changed_what_is_replaced(self):
        with (
            mock.patch.object(auth, "get_credentials", None),
            self.assertRaisesMessage(RuntimeError, "get_credentials"),
        ):
            passkey_stored.install()


@override_settings(ACCOUNT_RATE_LIMITS={"login_failed": "100/m/ip,3/m/key"})
class PasskeyPagesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user()
        add_totp(self.user)
        self.passkey = SoftPasskey()

    def add_passkey(self, client):
        client.force_login(self.user)
        confirm_second_factor(client, self.user)
        page = client.get(reverse("mfa_add_webauthn"))
        self.assertEqual(page.status_code, 200)
        return client.post(
            reverse("mfa_add_webauthn"),
            {"name": "Soft key", "credential": json.dumps(self.passkey.register(js_data(page)))},
        )

    def test_a_real_passkey_is_added_then_answers_the_second_factor_and_the_confirmation(self):
        _bad_row(self.user)  # an old row that can't answer doesn't stop the others
        with self.assertLogs("superapp.apps.authentication.passkey_stored", "WARNING"):
            added = self.add_passkey(self.client)
            self.assertEqual(added.status_code, 302)
            self.assertTrue(Authenticator.objects.filter(user=self.user, data__name="Soft key").exists())
            self.client.logout()
            self.assertEqual(sign_in(self.client, self.user)["Location"], reverse("mfa_authenticate"))
            step = self.client.get(reverse("mfa_authenticate"))
            # Started by allauth's onload.js from a data block: no inline script for the policy to block.
            self.assertContains(step, 'data-allauth-onload="allauth.webauthn.forms.authenticateForm"')
            self.assertContains(step, "account/js/onload.js")
            answer = self.passkey.use(js_data(step))
            done = self.client.post(reverse("mfa_authenticate"), {"credential": json.dumps(answer)})
            self.assertEqual(done.status_code, 302)
            self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))
            confirm = self.client.get(reverse("mfa_reauthenticate_webauthn"))
            answer = self.passkey.use(js_data(confirm))
            confirmed = self.client.post(reverse("mfa_reauthenticate_webauthn"), {"credential": json.dumps(answer)})
        self.assertEqual(confirmed.status_code, 302)
        self.assertNotEqual(confirmed["Location"], reverse("account_login"))

    def test_a_number_for_the_client_data_is_refused_on_the_add_page(self):
        self.client.force_login(self.user)
        confirm_second_factor(self.client, self.user)
        page = self.client.get(reverse("mfa_add_webauthn"))
        answer = self.passkey.register(js_data(page))
        answer["response"]["clientDataJSON"] = HUGE
        with mock.patch.object(audit, "record") as record:
            refused = self.client.post(reverse("mfa_add_webauthn"), {"credential": json.dumps(answer)})
        self.assertEqual(refused.status_code, 200)
        self.assertFalse(Authenticator.objects.filter(user=self.user, type=Authenticator.Type.WEBAUTHN).exists())
        record.assert_called_once()
        self.assertEqual(record.call_args.kwargs["details"]["reason"], passkey_tries.UNREADABLE)

    def test_a_key_the_rules_refuse_is_said_in_words(self):
        self.passkey = SoftPasskey.rsa(1024)
        refused = self.add_passkey(self.client)
        self.assertEqual(refused.status_code, 200)
        self.assertContains(refused, "of a kind or size")

    def test_unreadable_answers_at_the_second_factor_count_by_address_never_against_the_account(self):
        sign_in(self.client, self.user)
        with mock.patch.object(audit, "record") as record:
            for answer in ('{"id": "x"}', "[" * 20000 + "]" * 20000, json.dumps(used_answer(signature=HUGE))):
                page = self.client.post(reverse("mfa_authenticate"), {"credential": answer})
                self.assertEqual(page.status_code, 200)
        self.assertEqual(record.call_count, 3)
        for call in record.call_args_list:
            self.assertEqual(call.args[0], passkey_tries.ACTION)
            self.assertEqual(call.kwargs["actor"], self.user)
            self.assertEqual(call.kwargs["details"]["reason"], passkey_tries.UNREADABLE)
        self.assertIsNone(lockout.locked_until(self.user))
        self.assertFalse(passkey_tries.has_tries(_request()))  # the address used its 3 tries


def _request():
    request = RequestFactory().post("/accounts/2fa/webauthn/login/")
    SessionMiddleware(lambda r: None).process_request(request)
    return request


@override_settings(ACCOUNT_RATE_LIMITS={"login_failed": "100/m/ip,2/m/key"})
class PasskeySignInTests(TestCase):
    """The passkey sign-in without a session (MFA_PASSKEY_LOGIN_ENABLED), through its form."""

    def setUp(self):
        cache.clear()

    def post(self, answer):
        request = _request()
        with context.request_context(request):
            form = LoginPasskeyForm(data={"credential": answer})
            return form.is_valid(), form.errors.as_data().get("credential", [None])[0]

    def test_the_address_limit_refuses_before_the_check_and_says_it_once(self):
        user = make_user()
        naming = used_answer()  # an answer naming the account, as anyone can write one
        naming["response"]["userHandle"] = b64(user_pk_to_url_str(user).encode())
        stranger = json.dumps(naming)
        with mock.patch.object(audit, "record") as record:
            for _ in range(2):
                self.assertFalse(self.post(stranger)[0])
            with mock.patch.object(auth, "complete_authentication") as checked:
                for _ in range(3):
                    ok, error = self.post(stranger)
                    self.assertFalse(ok)
                    self.assertEqual(error.code, "too_many_login_attempts")
                checked.assert_not_called()
        results = [call.kwargs["result"] for call in record.call_args_list]
        self.assertEqual(results, [audit.FAILED, audit.FAILED, audit.DENIED])  # the others only counted
        self.assertTrue(all(call.kwargs["actor"] is None for call in record.call_args_list))
        self.assertIsNone(lockout.locked_until(user))

    def test_an_answer_no_browser_made_is_a_refusal_not_an_error(self):
        for answer in ('{"id": "x"}', '{"id": "x", "rawId": "eA"}', json.dumps(used_answer(extensions=b"\x81" * 600))):
            cache.clear()
            with self.subTest(answer=answer[:30]):
                ok, error = self.post(answer)
                self.assertFalse(ok)
                self.assertEqual(error.code, "incorrect_code")


class PasskeyFormSettingsTests(SimpleTestCase):
    def test_allauth_uses_the_passkey_forms_and_the_check_passes(self):
        self.assertEqual(settings.MFA_FORMS["add_webauthn"], "superapp.apps.authentication.forms.AddPasskeyForm")
        self.assertEqual(settings.MFA_FORMS["login_webauthn"], "superapp.apps.authentication.forms.LoginPasskeyForm")
        self.assertEqual(check_passkey_forms(), [])

    def test_a_project_form_that_skips_the_checks_is_reported(self):
        forms = {**settings.MFA_FORMS, "add_webauthn": "allauth.mfa.webauthn.forms.AddWebAuthnForm"}
        with self.settings(MFA_FORMS=forms):
            self.assertEqual([warning.id for warning in check_passkey_forms()], ["authentication.W020"])
