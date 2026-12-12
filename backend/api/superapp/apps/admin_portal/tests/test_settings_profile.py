"""Settings › Personal details and its sections (settings_groups/profile.py, profile_sections.py, personal_pages.py):
the portal's own sections, and those another app registers, with their order, visibility, actions, rows, tables,
notes and forms (edited in the dialog or on the page)."""

import json
import re

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ..settings_groups.profile import (
    ProfileNote,
    ProfileRow,
    ProfileSection,
    ProfileTable,
    ProfileTableRow,
    all_sections,
    register_profile_section,
    section_url,
    unregister_profile_section,
)
from ..ui import preferences
from ..ui.containers import opens
from ..ui.pages import Action, MenuItem

PROFILE = "admin:settings_profile"
DIALOG = {"HTTP_X_UI_CONTAINER": "dialog", "HTTP_HX_REQUEST": "true"}


def _user(name, **flags):
    user_model = get_user_model()
    fields = {user_model.USERNAME_FIELD: name, "is_active": True, "is_staff": True, "email": f"{name}@example.com"}
    return user_model.objects.create(**{**fields, **flags})


def edit_url(key):
    return reverse("admin:settings_profile_edit", args=[key])


def keys(page):
    return re.findall(r'data-profile-section="([^"]+)"', page.content.decode())


class NicknameForm(forms.Form):
    nickname = forms.CharField(max_length=20)


class DeviceSection(ProfileSection):
    """An app's section with everything a section can show."""

    key = "devices"
    title = "Devices"
    description = "Where you work from."
    order = 350

    def actions(self, request):
        return [Action("Add device", href="/devices/add/", icon="plus", attrs=opens("dialog"))]

    def rows(self, request):
        forget = Action("Forget", href="/devices/forget/")
        row = ProfileRow("Main device", "Laptop", hint="Used last", info="The one you use most", badge=("ok", "Trusted"),
                         action=forget)  # fmt: skip
        return [row]

    def table(self, request):
        menu = [MenuItem("Rename", href="/devices/1/rename/")]
        return ProfileTable(["Name", "Kind"], [ProfileTableRow(["Laptop", "Computer"], badges=[("neutral", "Default")],
                                                               menu=menu)])  # fmt: skip

    def note(self, request):
        return ProfileNote("Devices sign out after a month.", links=[Action("Learn more", href="/devices/help/")])


class NicknameSection(ProfileSection):
    """An app's section edited in the dialog: a form, its save and its toast."""

    key = "nickname"
    title = "Nickname"
    order = 150
    form_class = NicknameForm
    saved_message = "Nickname saved"
    saved = None

    def save(self, request, form):
        NicknameSection.saved = form.cleaned_data["nickname"]


class RegisteredTestCase(TestCase):
    def setUp(self):
        self.ada = _user("ada", first_name="Ada", last_name="Lovelace")
        self.client.force_login(self.ada)

    def register(self, section):
        register_profile_section(section)
        self.addCleanup(unregister_profile_section, section.key)


class PortalSectionsTests(RegisteredTestCase):
    def test_the_portals_own_sections_in_their_order(self):
        page = self.client.get(reverse(PROFILE))
        self.assertEqual(keys(page), ["user", "sign-in", "language"])
        self.assertContains(page, '<h1 class="el-title" data-guide="page-title">Personal details</h1>', html=True)
        self.assertContains(page, "Ada Lovelace")
        self.assertContains(page, f'href="{edit_url("user")}"')
        self.assertContains(page, "data-ui-dialog")

    def test_language_auto_detect_names_the_browsers_language(self):
        page = self.client.get(reverse(PROFILE), HTTP_ACCEPT_LANGUAGE="de-AT,de;q=0.9,en;q=0.5")
        self.assertContains(page, "Auto-detect chooses Deutsch, the language your browser asks for.")
        self.assertContains(page, '<option value="" selected>Auto-detect</option>', html=True)

    def test_language_is_saved_with_its_cookie_and_back_to_its_section(self):
        response = self.client.post(edit_url("language"), {"language": "de"})
        self.assertRedirects(response, section_url("language"), fetch_redirect_response=False)
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "de")
        self.assertEqual(preferences.stored(self.ada)["language"], "de")
        self.assertEqual(self.client.get(edit_url("language")).status_code, 302)  # it is on the page itself

    def test_a_wrong_language_comes_back_on_the_page(self):
        response = self.client.post(edit_url("language"), {"language": "xx"})
        self.assertContains(response, "Couldn't save", status_code=400)
        self.assertContains(response, 'data-dirty-start', status_code=400)
        self.assertEqual(preferences.stored(self.ada)["language"], "")

    def test_the_name_dialog_and_its_page(self):
        dialog = self.client.get(edit_url("user"), **DIALOG)
        self.assertContains(dialog, "data-ui-frame")
        self.assertNotContains(dialog, "el-sidebar")
        page = self.client.get(edit_url("user"))  # without scripts: a page of the admin
        self.assertContains(page, 'name="first_name"')
        self.assertContains(page, f'href="{section_url("user")}"')  # Cancel
        bad = self.client.post(edit_url("user"), {"first_name": "x" * 300, "last_name": ""}, **DIALOG)
        self.assertEqual(bad.status_code, 422)

    def test_a_section_nobody_sees_or_without_a_form_has_no_edit_page(self):
        self.assertEqual(self.client.get(edit_url("sign-in")).status_code, 404)
        self.assertEqual(self.client.get(edit_url("nothing")).status_code, 404)


class RegisteredSectionsTests(RegisteredTestCase):
    def test_an_apps_section_shows_everything_it_says(self):
        self.register(DeviceSection())
        page = self.client.get(reverse(PROFILE))
        self.assertEqual(keys(page), ["user", "sign-in", "devices", "language"])
        body = page.content.decode()
        devices = body[body.index('id="section-devices"'):body.index('id="section-language"')]
        for text in ("Devices", "Where you work from.", "Add device", "Main device", "Laptop", "Used last", "Trusted",
                     "The one you use most", "Forget", "Kind", "Computer", "Default", "/devices/1/rename/",
                     "Devices sign out after a month.", "Learn more"):  # fmt: skip
            with self.subTest(text):
                self.assertIn(text, devices)
        self.assertIn('data-label="Kind"', devices)  # a phone's rows name each value

    def test_permission_and_visibility(self):
        class Hidden(DeviceSection):
            def is_visible(self, request):
                return False

        class NeedsPermission(DeviceSection):
            key = "secret"
            permission = "auth.view_group"

        self.register(Hidden())
        self.register(NeedsPermission())
        self.assertEqual(keys(self.client.get(reverse(PROFILE))), ["user", "sign-in", "language"])
        root = _user("root", is_superuser=True)
        self.client.force_login(root)
        self.assertIn("secret", keys(self.client.get(reverse(PROFILE))))

    def test_a_section_under_a_taken_key_replaces_it(self):
        class OwnSignIn(DeviceSection):
            key = "sign-in"
            title = "How you sign in"

        self.register(OwnSignIn())
        page = self.client.get(reverse(PROFILE))
        self.assertEqual(keys(page).count("sign-in"), 1)
        self.assertContains(page, "How you sign in")
        self.assertNotContains(page, "It is never changed here.")
        unregister_profile_section("sign-in")
        self.assertIn("It is never changed here.", self.client.get(reverse(PROFILE)).content.decode())
        self.assertEqual([section.key for section in all_sections()], ["user", "sign-in", "language"])

    def test_a_section_needs_a_key_and_a_title(self):
        with self.assertRaises(ValueError):
            register_profile_section(ProfileSection())

    def test_a_form_section_edits_in_the_dialog_and_re_renders_in_place(self):
        self.register(NicknameSection())
        page = self.client.get(reverse(PROFILE))
        self.assertContains(page, f'href="{edit_url("nickname")}"')
        self.assertContains(page, 'aria-label="Edit nickname"')
        saved = self.client.post(edit_url("nickname"), {"nickname": "Countess"}, **DIALOG)
        self.assertEqual(saved.status_code, 204)
        self.assertEqual(json.loads(saved["HX-Trigger"]), {"ui:saved": {"refresh": ["section-nickname"]}})
        self.assertEqual(NicknameSection.saved, "Countess")
        region = self.client.get(reverse(PROFILE), HTTP_HX_REQUEST="true", HTTP_HX_TARGET="section-nickname")
        self.assertContains(region, 'id="section-nickname"')
        self.assertNotContains(region, 'id="section-user"')
        self.assertContains(region, "Nickname saved")

    def test_without_scripts_the_form_is_a_page_and_back_to_its_section(self):
        self.register(NicknameSection())
        response = self.client.post(edit_url("nickname"), {"nickname": "Countess"})
        self.assertRedirects(response, section_url("nickname"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse(PROFILE)), "Nickname saved")
        invalid = self.client.post(edit_url("nickname"), {"nickname": ""})
        self.assertContains(invalid, "This field is required.", status_code=422)

    def test_the_section_edit_needs_the_csrf_token(self):
        from django.test import Client

        self.register(NicknameSection())
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.ada)
        self.assertEqual(client.post(edit_url("nickname"), {"nickname": "Countess"}).status_code, 403)
