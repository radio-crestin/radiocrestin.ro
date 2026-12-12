"""Personal settings (settings_groups/personal.py, personal_pages.py): everyone's own personal details, appearance and
notification preferences, a page each; Appearance and Notifications apply each choice at once. Personal details' own
sections and their API: test_settings_profile.py."""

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


def edit_url(key):
    return reverse("admin:settings_profile_edit", args=[key])
APPEARANCE = "admin:settings_appearance"
NOTIFICATIONS = "admin:settings_notifications"


def _user(name, **flags):
    user_model = get_user_model()
    fields = {user_model.USERNAME_FIELD: name, "is_active": True, "is_staff": True, "email": f"{name}@example.com"}
    return user_model.objects.create(**{**fields, **flags})


APPEARANCE_DATA = {"theme": "dark", "density": "compact", "motion": "reduced", "page_width": "full"}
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
        self.assertContains(profile, f'href="{edit_url("user")}"')  # the name: Edit, in the dialog
        self.assertContains(self.client.get(edit_url("user")), 'name="first_name"')
        self.assertContains(profile, '<select name="language"')  # the language: on the page
        appearance = self.client.get(reverse(APPEARANCE))
        for text in ("Mode", "Density", "Motion", "Page width", "Dashboard", "Set by the project for everyone."):
            self.assertContains(appearance, text)
        self.assertNotContains(appearance, '<select name="language"')  # on Personal details
        self.assertContains(appearance, 'name="theme" value="system"')  # nothing chosen yet: System
        notifications = self.client.get(reverse(NOTIFICATIONS))
        for text in ("Action required", "Updates", "In the app", "By email"):
            self.assertContains(notifications, text)

    def test_the_profile_saves_the_name_and_audits_it(self):
        response = self.client.post(edit_url("user"), {"first_name": "Ada", "last_name": "Lovelace"})
        self.assertRedirects(response, f"{reverse(PROFILE)}#section-user", fetch_redirect_response=False)
        self.ada.refresh_from_db()
        self.assertEqual((self.ada.first_name, self.ada.last_name), ("Ada", "Lovelace"))
        event = AuditEvent.objects.get(action="account.profile_changed")
        self.assertEqual(event.details["fields"], ["First name", "Last name"])
        self.assertContains(self.client.get(reverse(PROFILE)), "Profile saved")

    def test_an_unchanged_profile_writes_no_audit_entry(self):
        self.client.post(edit_url("user"), {"first_name": "Ada", "last_name": "Lovelace"})
        self.client.post(reverse(PROFILE), {"first_name": "Ada", "last_name": "Lovelace"})  # the older form
        self.assertEqual(AuditEvent.objects.filter(action="account.profile_changed").count(), 1)

    def test_the_sign_in_name_and_the_email_are_not_changed_here(self):
        data = {"first_name": "Ada", "last_name": "", "username": "root", "email": "thief@example.net"}
        self.client.post(edit_url("user"), data)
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
        page = self.client.get(edit_url("user"))
        self.assertNotIn(user_model.USERNAME_FIELD, page.context["form"].fields)

    @override_settings(
        UNFOLD={**settings.UNFOLD, "ACCOUNT": {"navigation": [{"title": "Account", "link": "/accounts/email/"}]}}
    )
    def test_the_email_links_to_the_account_pages(self):
        # In the User section's dialog, under its fields: its one "Edit", as Stripe's.
        self.assertNotContains(self.client.get(reverse(PROFILE)), "Change in account settings")
        dialog = self.client.get(edit_url("user"), HTTP_X_UI_CONTAINER="dialog")
        self.assertContains(dialog, 'href="/accounts/email/"')
        self.assertContains(dialog, "Change in account settings")

    def test_appearance_without_scripts_saves_every_value(self):
        response = self.client.post(reverse(APPEARANCE), {**APPEARANCE_DATA, "language": "de"})
        self.assertRedirects(response, reverse(APPEARANCE), fetch_redirect_response=False)
        # The language is Personal details': a language posted here (an older form) changes nothing.
        self.assertEqual(preferences.stored(self.ada), {**APPEARANCE_DATA, "language": "", "shortcuts": ""})
        self.assertNotIn(settings.LANGUAGE_COOKIE_NAME, response.cookies)
        page = self.client.get(reverse(APPEARANCE))
        self.assertContains(page, 'data-ui-theme="dark"')  # the next page starts dark
        self.assertContains(page, 'data-density="compact"')
        self.assertContains(page, 'data-page-width="full"')  # every page as wide as a list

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
        for url, data in ((reverse(PROFILE), {"first_name": "X"}), (edit_url("user"), {"first_name": "X"}),
                          (edit_url("language"), {"language": "de"}),
                          (reverse(APPEARANCE), APPEARANCE_DATA),
                          (reverse("admin:settings_appearance_apply"), {"theme": "dark"})):  # fmt: skip
            with self.subTest(url):
                self.assertEqual(client.post(url, data).status_code, 403)


class OneLanguageTests(TestCase):
    """With one language there is nothing to choose: no Language section on Personal details, no language in the
    account menu or Unfold's switch; with more, all three offer them."""

    def setUp(self):
        self.ada = _user("ada")
        self.client.force_login(self.ada)

    def _choices(self):
        page = self.client.get(reverse(PROFILE))
        return (
            'data-profile-section="language"' in page.content.decode(),  # Personal details
            'role="menuitemradio"' in page.content.decode(),  # the account menu, on every page
            bool(page.context["show_languages"]),  # Unfold's switch
        )

    def test_several_languages_are_offered_everywhere(self):
        self.assertGreater(len(settings.LANGUAGES), 1)
        self.assertEqual(self._choices(), (True, True, True))

    @override_settings(LANGUAGES=[("en", "English")])
    def test_one_language_is_offered_nowhere(self):
        self.assertEqual(self._choices(), (False, False, False))

    @override_settings(LANGUAGES=[("en", "English")])
    def test_no_language_can_be_set(self):
        self.assertEqual(self.client.post(edit_url("language"), {"language": "de"}).status_code, 404)
        refused = self.client.post(reverse("admin:settings_appearance_apply"), {"language": "de"})
        self.assertEqual(refused.status_code, 400)  # no language to apply
        self.assertEqual(preferences.stored(self.ada)["language"], "")
        response = self.client.post(reverse(APPEARANCE), APPEARANCE_DATA)  # Appearance saves as always
        self.assertRedirects(response, reverse(APPEARANCE), fetch_redirect_response=False)
        self.assertEqual(preferences.stored(self.ada)["theme"], "dark")
