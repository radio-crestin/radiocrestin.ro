import os
from unittest import mock

from django.core import mail
from django.test import SimpleTestCase

from superapp.apps.authentication.settings import CONSOLE_MAIL, SETTINGS_PAGE_MAIL, configure_mail

NO_PROVIDER = {key: value for key, value in os.environ.items() if not key.startswith("RESEND_")}


class MailTests(SimpleTestCase):
    """Mail is only sent through a configured provider; without one it is printed to the log, never sent."""

    def configured(self, main_settings, **environ):
        with mock.patch.dict(os.environ, {**NO_PROVIDER, **environ}, clear=True):
            configure_mail(main_settings)
        return main_settings

    def test_without_a_provider_mail_is_printed_to_the_log(self):
        self.assertEqual(self.configured({})["EMAIL_BACKEND"], CONSOLE_MAIL)

    def test_an_empty_api_key_is_no_provider(self):
        self.assertEqual(self.configured({}, RESEND_API_KEY="")["EMAIL_BACKEND"], CONSOLE_MAIL)

    def test_with_admin_portal_only_the_fallback_of_settings_mail_is_the_console(self):
        configured = self.configured({"EMAIL_BACKEND": SETTINGS_PAGE_MAIL})
        self.assertEqual(configured["EMAIL_BACKEND"], SETTINGS_PAGE_MAIL)
        self.assertEqual(configured["SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND"], CONSOLE_MAIL)

    def test_the_projects_own_choices_stay(self):
        own = "myproject.mail.Backend"
        self.assertEqual(self.configured({"EMAIL_BACKEND": own}), {"EMAIL_BACKEND": own})
        self.assertEqual(self.configured({"EMAIL_HOST": "smtp.example.com"}), {"EMAIL_HOST": "smtp.example.com"})
        configured = self.configured(
            {"EMAIL_BACKEND": SETTINGS_PAGE_MAIL, "SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND": own}
        )
        self.assertEqual(configured["SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND"], own)

    def test_resend_sends_through_its_smtp_relay(self):
        configured = self.configured({}, RESEND_API_KEY="re_key", RESEND_FROM_EMAIL="noreply@example.com")
        self.assertEqual(configured["EMAIL_BACKEND"], "django.core.mail.backends.smtp.EmailBackend")
        self.assertEqual(configured["EMAIL_HOST"], "smtp.resend.com")
        self.assertEqual(configured["EMAIL_HOST_PASSWORD"], "re_key")
        self.assertEqual(configured["DEFAULT_FROM_EMAIL"], "noreply@example.com")

    def test_tests_keep_djangos_locmem_backend(self):
        mail.send_mail("Subject", "Body", "from@example.com", ["to@example.com"])
        self.assertEqual(len(mail.outbox), 1)
