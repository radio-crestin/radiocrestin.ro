import re

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..adapters import SuperAppAccountAdapter

User = get_user_model()
PASSWORD = "demo-password-for-tests"
SIGNED_COOKIES = "django.contrib.sessions.backends.signed_cookies"


def _staff_user(email="staff@example.com", **extra):
    user = User.objects.create_user(email, password=PASSWORD)
    for key, value in {"is_staff": True, **extra}.items():
        setattr(user, key, value)
    user.save()
    return user


class UserVerificationTests(TestCase):
    """A real user is never Django-anonymous; "not verified yet" is User.is_unverified."""

    def test_unverified_staff_user_gets_assigned_permissions(self):
        user = _staff_user()
        user.user_permissions.add(
            Permission.objects.get(codename="view_user", content_type__app_label="authentication")
        )
        user = User.objects.get(pk=user.pk)  # fresh permission cache

        self.assertIsNone(user.email_verified)
        self.assertFalse(user.is_anonymous)
        self.assertTrue(user.is_authenticated)
        self.assertTrue(user.is_unverified)
        self.assertTrue(user.has_perm("authentication.view_user"))

    def test_verified_email_or_phone_clears_is_unverified(self):
        user = _staff_user()
        user.email_verified = timezone.now()
        self.assertFalse(user.is_unverified)
        user.email_verified, user.phone_number_verified = None, timezone.now()
        self.assertFalse(user.is_unverified)


class LoginTests(TestCase):
    def test_login_url_defaults_to_allauth_login_page(self):
        if getattr(settings, "SUPERAPP_LOGIN_URL", None) is None:
            self.assertEqual(settings.LOGIN_URL, "account_login")

    def test_login_page_renders_without_signup_link(self):
        response = self.client.get(reverse("account_login"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, reverse("account_signup"))

    def test_sign_in_pages_run_under_the_strict_policy(self):
        """The sign-in layout loads the admin theme's Alpine CSP build and no inline script without the nonce."""
        response = self.client.get(reverse("account_login"))
        body = response.content.decode()
        self.assertIn("admin_portal/theme/vendor/alpine.min.js", body)
        self.assertNotIn("unfold/js/alpine/alpine.js", body)
        for tag in re.findall(r"<script\b[^>]*>", body):
            if "src=" not in tag and "application/json" not in tag:
                self.assertIn("nonce=", tag)
        self.assertEqual(re.findall(r"\s(on[a-z]+)=[\"']", body), [])

    def test_user_logs_in_with_email_and_password(self):
        user = _staff_user()
        response = self.client.post(reverse("account_login"), {"login": user.email, "password": PASSWORD})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_homepage_login_redirects_with_query_string(self):
        response = self.client.get(reverse("homepage_login") + "?next=/admin/")
        self.assertRedirects(response, reverse("account_login") + "?next=/admin/", fetch_redirect_response=False)


class SignupTests(TestCase):
    def test_signup_is_closed_by_default(self):
        response = self.client.post(
            reverse("account_signup"),
            {"email": "new@example.com", "password1": PASSWORD, "password2": PASSWORD},
        )
        self.assertContains(response, "Sign Up Closed")
        self.assertFalse(User.objects.filter(email="new@example.com").exists())

    @override_settings(SUPERAPP_ACCOUNT_SIGNUP_OPEN=True)
    def test_signed_up_users_never_get_staff_or_superuser(self):
        request = RequestFactory().get("/")
        adapter = SuperAppAccountAdapter(request)
        self.assertTrue(adapter.is_open_for_signup(request))
        user = adapter.new_user(request)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)


class SettingsTests(TestCase):
    def test_extend_settings_without_admin_portal_settings(self):
        """No KeyError when this app's settings run before admin-portal's (or without it)."""
        from ..settings import extend_superapp_settings

        main_settings = {"INSTALLED_APPS": [], "MIDDLEWARE": [], "SESSION_ENGINE": SIGNED_COOKIES}
        extend_superapp_settings(main_settings)

        self.assertEqual(main_settings["UNFOLD"]["SIDEBAR"]["navigation"][0]["title"], "Users")
        self.assertEqual(len(main_settings["UNFOLD"]["TABS"]), 1)
        self.assertNotIn("allauth.usersessions", main_settings["INSTALLED_APPS"])

    def test_usersessions_installed_with_database_sessions(self):
        from ..settings import extend_superapp_settings

        main_settings = {
            "INSTALLED_APPS": [],
            "MIDDLEWARE": [],
            "SESSION_ENGINE": "django.contrib.sessions.backends.db",
        }
        extend_superapp_settings(main_settings)

        self.assertIn("allauth.usersessions", main_settings["INSTALLED_APPS"])
        self.assertIn("allauth.usersessions.middleware.UserSessionsMiddleware", main_settings["MIDDLEWARE"])


def _project_section(request, user):
    from superapp.apps.admin_portal.ui.pages import DetailRow
    from superapp.apps.admin_portal.ui.record import DetailSection

    return [DetailSection("Project", [DetailRow("Shown for", user.email)])]


class UserSectionsHookTests(TestCase):
    """SUPERAPP_USER_SECTIONS: the project's own sections on a user's page."""

    def test_the_projects_sections_show_on_the_users_page(self):
        admin_user = _staff_user("root@example.com", is_superuser=True)
        target = _staff_user("someone@example.com")
        self.client.force_login(admin_user)
        hook = "superapp.apps.authentication.tests.test_authentication._project_section"
        with self.settings(SUPERAPP_USER_SECTIONS=[hook]):
            page = self.client.get(reverse("admin:authentication_user_change", args=(target.pk,)))
        self.assertContains(page, "Shown for")
