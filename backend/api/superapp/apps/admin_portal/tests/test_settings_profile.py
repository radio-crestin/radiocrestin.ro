"""Settings › Personal details and its sections (settings_groups/profile.py, profile_sections.py, personal_pages.py):
the portal's own sections, and those another app registers, with their order, visibility, actions, rows, tables,
notes and forms (edited in the dialog or on the page); what an app adds to another's section; a section that stands
for several; the pictures a section loads; a table's sortable column; and Stripe's layout."""

import datetime as dt
import json
import re
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from ..settings_groups.profile import (
    ProfileColumn,
    ProfileNote,
    ProfileRow,
    ProfileSection,
    ProfileTable,
    ProfileTableRow,
    all_sections,
    extend_profile_section,
    register_profile_section,
    section_url,
    unextend_profile_section,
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


def section_html(page, key):
    """One section's markup, from its opening tag to the next section's (or the page's end)."""
    body = page.content.decode()
    start = body.index(f'id="section-{key}"')
    following = body.find('data-profile-section="', body.index('data-profile-section="', start) + 1)
    return body[start:following if following != -1 else len(body)]


def labels(markup):
    return [label.strip() for label in re.findall(r'<dt class="el-pro-label">([^<]+)', markup)]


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
        self.assertEqual(keys(page), ["user", "language"])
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
        self.assertEqual(keys(page), ["user", "devices", "language"])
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
        self.assertEqual(keys(self.client.get(reverse(PROFILE))), ["user", "language"])
        root = _user("root", is_superuser=True)
        self.client.force_login(root)
        self.assertIn("secret", keys(self.client.get(reverse(PROFILE))))

    def test_a_section_under_a_taken_key_replaces_it(self):
        class OwnLanguage(DeviceSection):
            key = "language"
            title = "Words and numbers"

        self.register(OwnLanguage())
        page = self.client.get(reverse(PROFILE))
        self.assertEqual(keys(page).count("language"), 1)
        self.assertContains(page, "Words and numbers")
        self.assertNotContains(page, "The admin's language, in every browser you sign in from.")
        unregister_profile_section("language")
        self.assertContains(self.client.get(reverse(PROFILE)), "in every browser you sign in from.")
        self.assertEqual([section.key for section in all_sections()], ["user", "language"])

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


class UserSectionTests(RegisteredTestCase):
    """Stripe's User section: Name, how the person signs in (read only), one "Edit" for the dialog."""

    def test_name_sign_in_name_password_and_email_without_a_description(self):
        user = section_html(self.client.get(reverse(PROFILE)), "user")
        self.assertEqual(labels(user), ["Name", "Username", "Password", "Email"])
        for text in ("Ada Lovelace", "ada", "••••••••••", "ada@example.com"):
            with self.subTest(text):
                self.assertIn(text, user)
        self.assertNotIn("el-pro-desc", user)  # Stripe's has no line under its title
        self.assertIn('data-tip="Kept only as a one-way hash: nobody can read it, not even an administrator."', user)
        self.assertEqual(user.count("data-ui-dialog"), 1)  # one Edit
        self.assertNotIn('name="email"', user)

    def test_a_password_that_isnt_set_says_so(self):
        self.ada.set_unusable_password()
        self.ada.save()
        self.client.force_login(self.ada)
        user = section_html(self.client.get(reverse(PROFILE)), "user")
        self.assertNotIn("••••••••••", user)
        self.assertIn("Not set", user)

    def test_stripes_layout(self):
        user = section_html(self.client.get(reverse(PROFILE)), "user")
        self.assertIn('<h2 id="section-user-title" class="el-pro-title">User</h2>', user)
        self.assertIn('<dl class="el-pro-list">', user)
        self.assertIn('class="el-pro-row"', user)
        self.assertIn('class="el-pro-info"', user)
        self.assertRegex(user, r'<a href="[^"]+/user/edit/"[^>]*class="el-btn el-btn-sm"[^>]*>.*?<svg.*?Edit</a>')


class ExtensionTests(RegisteredTestCase):
    """What an app adds to another app's section (extend_profile_section)."""

    def extend(self, key, **kwargs):
        extension = extend_profile_section(key, **kwargs)
        self.addCleanup(unextend_profile_section, key, extension)
        return extension

    @staticmethod
    def password_rows(request):
        change = Action("Change password", href="/accounts/password/change/")
        return [ProfileRow("Password", "kept by the app", key="password", action=change),
                ProfileRow("Recovery phone", "+40 700 000 000", key="phone")]  # fmt: skip

    def test_rows_take_their_keys_places_and_the_others_come_after(self):
        self.extend("user", rows=self.password_rows, actions=lambda request: [Action("Export", href="/export/")])
        page = self.client.get(reverse(PROFILE))
        user = section_html(page, "user")
        self.assertEqual(labels(user), ["Name", "Username", "Password", "Email", "Recovery phone"])
        self.assertIn("kept by the app", user)
        self.assertNotIn("••••••••••", user)
        self.assertLess(user.index("/export/"), user.index("/user/edit/"))  # an app's actions before Edit
        self.assertNotIn("/accounts/password/change/", user)  # a dialog section's row actions are in its dialog

    def test_the_dialog_offers_the_rows_actions_under_the_fields(self):
        self.extend("user", rows=self.password_rows)
        dialog = self.client.get(edit_url("user"), **DIALOG)
        self.assertContains(dialog, 'name="first_name"')
        self.assertContains(dialog, "el-pro-edit-actions")
        self.assertContains(dialog, 'href="/accounts/password/change/"')
        page = self.client.get(edit_url("user"))  # without scripts: the same on a page
        self.assertContains(page, 'href="/accounts/password/change/"')

    def test_a_section_not_edited_in_the_dialog_keeps_its_rows_actions(self):
        self.register(DeviceSection())
        forget = Action("Forget it", href="/x/")
        self.extend("devices", rows=lambda request: [ProfileRow("Backup", "Phone", action=forget)])
        devices = section_html(self.client.get(reverse(PROFILE)), "devices")
        self.assertIn("Forget it", devices)
        self.assertIn('class="el-pro-act"', devices)

    def test_permission_once_and_rows_or_actions(self):
        self.extend("user", rows=self.password_rows, permission="auth.view_group")
        self.extend("user", rows=self.password_rows, permission="auth.view_group")  # counts once
        self.assertNotIn("Recovery phone", section_html(self.client.get(reverse(PROFILE)), "user"))
        self.client.force_login(_user("root", is_superuser=True))
        user = section_html(self.client.get(reverse(PROFILE)), "user")
        self.assertEqual(user.count("Recovery phone"), 1)
        with self.assertRaises(ValueError):
            extend_profile_section("user")


class OneAccount(ProfileSection):
    order = 250

    def __init__(self, key, title):
        self.key, self.title = key, title

    def rows(self, request):
        return [ProfileRow("Account", self.title)]

    def image_sources(self, request):
        return ["https://img.example.com/a/b.png?size=40", "http://plain.example.com/x.png", "https://img.example.com/c"]


class AccountsSection(ProfileSection):
    """A section that stands for several: one per account (each names the pictures it shows)."""

    key = "accounts-of"
    title = "Accounts"
    order = 250

    def expand(self, request):
        return [OneAccount("account-1", "First account"), OneAccount("account-2", "Second account")]


class ExpandAndPicturesTests(RegisteredTestCase):
    def test_a_section_stands_for_several(self):
        self.register(AccountsSection())
        page = self.client.get(reverse(PROFILE))
        self.assertEqual(keys(page), ["user", "account-1", "account-2", "language"])
        region = self.client.get(reverse(PROFILE), HTTP_HX_REQUEST="true", HTTP_HX_TARGET="section-account-2")
        self.assertContains(region, "Second account")
        self.assertNotContains(region, "First account")

    def test_only_personal_details_loads_the_pictures_and_only_from_https(self):
        policy = self.client.get(reverse(PROFILE))["Content-Security-Policy"]
        self.assertNotIn("img.example.com", policy)
        self.register(AccountsSection())
        policy = self.client.get(reverse(PROFILE))["Content-Security-Policy"]
        images = next(part for part in policy.split(";") if part.strip().startswith("img-src"))
        self.assertEqual(images.split().count("https://img.example.com"), 1, policy)  # the origin, once, no path
        self.assertNotIn("plain.example.com", policy)
        self.assertNotIn("script-src https://img.example.com", policy)
        appearance = self.client.get(reverse("admin:settings_appearance"))["Content-Security-Policy"]
        self.assertNotIn("img.example.com", appearance)


class DatedSection(ProfileSection):
    key = "dated"
    title = "Dated"
    order = 450

    def table(self, request):
        rows = [ProfileTableRow(["Older", "1 May"], sort_values={"added": dt.date(2026, 5, 1)}),
                ProfileTableRow(["Newer", "2 May"], sort_values={"added": dt.date(2026, 5, 2)})]  # fmt: skip
        return ProfileTable(["Name", ProfileColumn("Date added", sort="added")], rows, sorted_by="added")


class SortableColumnTests(RegisteredTestCase):
    def test_a_column_sorts_the_table_both_ways(self):
        self.register(DatedSection())
        dated = section_html(self.client.get(reverse(PROFILE)), "dated")
        self.assertLess(dated.index("Older"), dated.index("Newer"))
        self.assertIn('aria-sort="ascending"', dated)
        self.assertIn('href="?dated-sort=-added#section-dated"', dated)
        dated = section_html(self.client.get(reverse(PROFILE), {"dated-sort": "-added"}), "dated")
        self.assertLess(dated.index("Newer"), dated.index("Older"))
        self.assertIn('aria-sort="descending"', dated)
        self.assertIn('href="?dated-sort=added#section-dated"', dated)
        dated = section_html(self.client.get(reverse(PROFILE), {"dated-sort": "nothing"}), "dated")
        self.assertLess(dated.index("Older"), dated.index("Newer"))  # a key no column sorts by changes nothing


class RowMenuTests(SimpleTestCase):
    """A table's "…" on Personal details is always in sight, as Stripe's; other tables bring it in on hover."""

    CSS = Path(__file__).resolve().parent.parent / "static/admin_portal/theme/ui.css"

    def test_always_shown_here_faded_in_elsewhere(self):
        css = self.CSS.read_text()
        self.assertIn(".el-pro-table .el-dt-related tbody .el-dt-menu .el-menu{opacity:1}", css)
        self.assertIn("@media (hover:hover){.el-dt-related tbody .el-dt-menu .el-menu{opacity:0;", css)
