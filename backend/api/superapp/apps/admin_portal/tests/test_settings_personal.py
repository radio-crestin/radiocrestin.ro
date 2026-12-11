"""Personal settings (settings_groups/personal.py, personal_pages.py): everyone's own profile, appearance and
notification preferences, a page each; Appearance and Notifications apply each choice at once."""

from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from ..audit.models import AuditEvent
from ..notifications import Kind, notify
from ..notifications.models import NotificationPreference
from ..settings_groups.personal import profile_fields
from ..ui import preferences
from ..ui.models import UserPreference

PROFILE = "admin:settings_profile"
APPEARANCE = "admin:settings_appearance"
NOTIFICATIONS = "admin:settings_notifications"


def _user(name, **flags):
    user_model = get_user_model()
    fields = {user_model.USERNAME_FIELD: name, "is_active": True, "is_staff": True, "email": f"{name}@example.com"}
    return user_model.objects.create(**{**fields, **flags})


APPEARANCE_DATA = {"theme": "dark", "density": "compact", "motion": "reduced", "page_width": "full", "language": "de"}
# Every box, as the page without scripts posts them: a hidden "" before each box, "on" after it when ticked.
NOTIFICATIONS_DATA = {
    "action_required_in_app": ["", "on"],
    "action_required_email": [""],
    "update_in_app": [""],
    "update_email": ["", "on"],
}


class PersonalPagesTests(TestCase):
    def setUp(self):
        self.ada = _user("ada")  # staff, no permission at all
        self.client.force_login(self.ada)

    def test_signed_out_people_are_sent_to_sign_in(self):
        self.client.logout()
        for name in (PROFILE, APPEARANCE, NOTIFICATIONS, "admin:settings_personal"):
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_everyone_signed_in_sees_their_own(self):
        profile = self.client.get(reverse(PROFILE))
        self.assertContains(profile, "ada@example.com")  # shown, not a field
        self.assertNotContains(profile, 'name="email"')
        self.assertNotContains(profile, 'name="username"')  # the sign-in name is shown, never changed here
        self.assertNotContains(profile, "Change in account settings")  # the example has no account pages
        self.assertContains(profile, 'name="first_name"')
        appearance = self.client.get(reverse(APPEARANCE))
        for text in ("Mode", "Density", "Motion", "Page width", "Language", "Dashboard", "Set by the project for everyone."):
            self.assertContains(appearance, text)
        self.assertContains(appearance, 'name="theme" value="system"')  # nothing chosen yet: System
        notifications = self.client.get(reverse(NOTIFICATIONS))
        for text in ("Action required", "Updates", "In the app", "By email"):
            self.assertContains(notifications, text)

    def test_the_profile_saves_the_name_and_audits_it(self):
        response = self.client.post(reverse(PROFILE), {"first_name": "Ada", "last_name": "Lovelace"})
        self.assertRedirects(response, reverse(PROFILE), fetch_redirect_response=False)
        self.ada.refresh_from_db()
        self.assertEqual((self.ada.first_name, self.ada.last_name), ("Ada", "Lovelace"))
        event = AuditEvent.objects.get(action="account.profile_changed")
        self.assertEqual(event.details["fields"], ["First name", "Last name"])
        self.assertContains(self.client.get(reverse(PROFILE)), "Profile saved")

    def test_an_unchanged_profile_writes_no_audit_entry(self):
        self.client.post(reverse(PROFILE), {"first_name": "Ada", "last_name": "Lovelace"})
        self.client.post(reverse(PROFILE), {"first_name": "Ada", "last_name": "Lovelace"})
        self.assertEqual(AuditEvent.objects.filter(action="account.profile_changed").count(), 1)

    def test_the_sign_in_name_and_the_email_are_not_changed_here(self):
        data = {"first_name": "Ada", "last_name": "", "username": "root", "email": "thief@example.net"}
        self.client.post(reverse(PROFILE), data)
        self.ada.refresh_from_db()
        self.assertEqual((self.ada.get_username(), self.ada.email), ("ada", "ada@example.com"))
        self.assertEqual(self.ada.first_name, "Ada")  # the names still save

    def test_the_sign_in_field_is_never_in_the_form_whatever_it_is(self):
        user_model = get_user_model()
        self.assertEqual(profile_fields(user_model), ["first_name", "last_name"])
        for sign_in in ("email", "first_name"):
            with self.subTest(sign_in), mock.patch.object(user_model, "USERNAME_FIELD", sign_in):
                found = profile_fields(user_model)
                self.assertNotIn(sign_in, found)
                self.assertNotIn("email", found)
        page = self.client.get(reverse(PROFILE))
        self.assertNotIn(user_model.USERNAME_FIELD, page.context["form"].fields)

    @override_settings(
        UNFOLD={**settings.UNFOLD, "ACCOUNT": {"navigation": [{"title": "Account", "link": "/accounts/email/"}]}}
    )
    def test_the_email_links_to_the_account_pages(self):
        page = self.client.get(reverse(PROFILE))
        link = '<a class="el-link" href="/accounts/email/">Change in account settings</a>'
        self.assertContains(page, link, html=True)

    def test_appearance_without_scripts_saves_every_value(self):
        response = self.client.post(reverse(APPEARANCE), APPEARANCE_DATA)
        self.assertRedirects(response, reverse(APPEARANCE), fetch_redirect_response=False)
        self.assertEqual(preferences.stored(self.ada), {**APPEARANCE_DATA, "shortcuts": ""})
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "de")
        page = self.client.get(reverse(APPEARANCE))
        self.assertContains(page, 'data-ui-theme="dark"')  # the next page starts dark
        self.assertContains(page, 'data-density="compact"')
        self.assertContains(page, 'data-page-width="full"')  # every page as wide as a list
        cleared = self.client.post(reverse(APPEARANCE), {**APPEARANCE_DATA, "language": ""})
        self.assertEqual(cleared.cookies[settings.LANGUAGE_COOKIE_NAME].value, "")  # deleted

    def test_wrong_values_are_shown_and_nothing_is_saved(self):
        response = self.client.post(reverse(APPEARANCE), {**APPEARANCE_DATA, "theme": "pink"})
        self.assertContains(response, "Select a valid choice.", status_code=400)
        self.assertFalse(UserPreference.objects.filter(user=self.ada).exists())

    def test_notifications_without_scripts_save_every_box(self):
        response = self.client.post(reverse(NOTIFICATIONS), NOTIFICATIONS_DATA)
        self.assertRedirects(response, reverse(NOTIFICATIONS), fetch_redirect_response=False)
        prefs = {p.kind: (p.in_app, p.email) for p in NotificationPreference.objects.filter(user=self.ada)}
        self.assertEqual(prefs, {"action_required": (True, False), "update": (False, True)})

    def test_notify_respects_what_was_saved(self):
        self.client.post(reverse(NOTIFICATIONS), NOTIFICATIONS_DATA)
        self.assertEqual(notify(self.ada, "An update"), [])
        self.assertEqual(len(notify(self.ada, "Do something", kind=Kind.ACTION_REQUIRED)), 1)

    def test_changes_need_the_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.ada)
        for name, data in ((PROFILE, {"first_name": "X"}), (APPEARANCE, APPEARANCE_DATA),
                           ("admin:settings_appearance_apply", {"theme": "dark"})):  # fmt: skip
            with self.subTest(name):
                self.assertEqual(client.post(reverse(name), data).status_code, 403)
