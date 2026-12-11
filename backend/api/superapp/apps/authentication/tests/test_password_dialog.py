"""The password change in admin_portal's dialog (views.PasswordChangeInDialog): the user asked for it in a modal,
for partners and staff; opened directly it stays allauth's page."""

from allauth.account.models import EmailAddress
from django.test import TestCase
from django.urls import reverse

from .helpers import PASSWORD, make_user

DIALOG = {"HTTP_X_UI_CONTAINER": "dialog", "HTTP_HX_REQUEST": "true"}
NEW = "Alta-parola-lunga-77"  # a test value only  gitleaks:allow


class PasswordChangeDialogTests(TestCase):
    def setUp(self):
        self.user = make_user()
        EmailAddress.objects.create(user=self.user, email=self.user.email, verified=True, primary=True)
        self.client.force_login(self.user)
        self.url = reverse("account_change_password")

    def test_the_dialog_renders_the_form_in_the_frame(self):
        dialog = self.client.get(self.url, **DIALOG)
        self.assertContains(dialog, "data-ui-frame")
        for name in ("oldpassword", "password1", "password2"):
            self.assertContains(dialog, f'name="{name}"')
        self.assertNotContains(dialog, "<html")

    def test_a_wrong_current_password_stays_in_the_dialog(self):
        response = self.client.post(self.url, {"oldpassword": "gresit", "password1": NEW, "password2": NEW}, **DIALOG)
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, "data-ui-frame", status_code=422)
        self.assertContains(response, "el-field-bad", status_code=422)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_success_closes_the_dialog_with_the_toast_and_keeps_the_session(self):
        response = self.client.post(self.url, {"oldpassword": PASSWORD, "password1": NEW, "password2": NEW}, **DIALOG)
        self.assertEqual(response.status_code, 204)
        self.assertIn("ui:saved", response["HX-Trigger"])
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW))
        self.assertIn("_auth_user_id", self.client.session)
        # The toast comes with the page that loads next.
        self.assertContains(self.client.get(reverse("admin:index")), "Password successfully changed.")

    def test_opened_directly_it_is_allauths_page(self):
        page = self.client.get(self.url)
        self.assertContains(page, "<html")
        response = self.client.post(self.url, {"oldpassword": PASSWORD, "password1": NEW, "password2": NEW})
        self.assertEqual(response.status_code, 302)

    def test_the_account_menu_opens_it_in_the_dialog(self):
        # Staff reach it from the account menu (UNFOLD ACCOUNT navigation; the theme prints data-ui-dialog).
        page = self.client.get(reverse("admin:index"))
        self.assertContains(page, f'href="{self.url}" data-ui-dialog')
