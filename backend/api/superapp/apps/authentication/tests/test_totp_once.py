from allauth.mfa.models import Authenticator
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from ..totp_once import LAST_STEP
from .helpers import add_totp, make_user, second_factor_required, sign_in, totp_code


class TotpCodeWorksOnceTests(TestCase):
    def test_a_code_signs_in_once_even_when_the_cache_forgets_it(self):
        user = make_user()
        secret = add_totp(user)
        code = totp_code(secret)

        sign_in(self.client, user)
        response = self.client.post(reverse("mfa_authenticate"), {"code": code})
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertIsInstance(Authenticator.objects.get(user=user, type="totp").data[LAST_STEP], int)

        # allauth's own marker lives in the cache; without it the stored step still refuses the code.
        cache.clear()
        other = self.client_class()
        sign_in(other, user)
        response = other.post(reverse("mfa_authenticate"), {"code": code})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", other.session)

    def test_an_older_code_is_refused_after_a_newer_one(self):
        user = make_user()
        secret = add_totp(user)
        totp = Authenticator.objects.get(user=user, type="totp")
        self.assertTrue(totp.wrap().validate_code(totp_code(secret)))
        cache.clear()
        with self.settings(MFA_TOTP_TOLERANCE=1):
            self.assertFalse(totp.wrap().validate_code(totp_code(secret, -1)))
            self.assertTrue(totp.wrap().validate_code(totp_code(secret, 1)))

    @second_factor_required
    def test_the_setup_code_is_used_up(self):
        user = make_user()
        sign_in(self.client, user)  # held on the setup, the first factor needs no second password
        page = self.client.get(reverse("mfa_activate_totp"))
        secret = page.context["form"].secret
        code = totp_code(secret)
        with self.captureOnCommitCallbacks(execute=True):  # allauth sends authenticator_added on commit
            response = self.client.post(reverse("mfa_activate_totp"), {"code": code})
        self.assertEqual(response.status_code, 302)
        totp = Authenticator.objects.get(user=user, type="totp")
        self.assertIsInstance(totp.data.get(LAST_STEP), int)

        cache.clear()
        self.assertFalse(totp.wrap().validate_code(code))
