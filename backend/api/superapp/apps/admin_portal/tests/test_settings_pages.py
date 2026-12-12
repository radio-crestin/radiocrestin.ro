"""The Settings pages as pages (settings_groups/views.py, personal_pages.py): a page per personal area under the
breadcrumb "Settings", a group's sections each saved alone (also by htmx, which gets only that section back), read-only
groups, the choices applied at once, the leave guard's dialog, and the search palette's "Go to" results."""

import json
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from ..audit.models import AuditEvent
from ..notifications.models import NotificationPreference
from ..settings_groups import versions
from ..settings_groups.models import GeneralSettings, MailSettings
from ..settings_groups.setup import MAIL_BACKEND
from ..ui import preferences, search

HTMX = {"HTTP_HX_REQUEST": "true"}
CRUMBS = re.compile(r'<nav class="el-crumbs"[^>]*>(.*?)</nav>', re.S)


def _user(name, *permissions, **flags):
    user_model = get_user_model()
    fields = {user_model.USERNAME_FIELD: name, "is_active": True, "is_staff": True, "email": f"{name}@example.com"}
    user = user_model.objects.create(**{**fields, **flags})
    for codename in permissions:
        user.user_permissions.add(
            Permission.objects.get(content_type__app_label="superapp_settings", codename=codename)
        )
    return user


def group_page(key):
    return reverse("admin:settings_group", args=[key])


def htmx_to(target, page):
    """The headers of an htmx request from ``page`` whose target is the element ``target``."""
    return {**HTMX, "HTTP_HX_TARGET": target, "HTTP_HX_CURRENT_URL": f"http://testserver{page}"}


class PersonalPageTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("ada"))

    def test_each_personal_page_has_the_crumb_settings_and_no_crumb_of_its_own(self):
        for name, title in (("admin:settings_profile", "Personal details"), ("admin:settings_appearance", "Appearance"),
                            ("admin:settings_notifications", "Notifications")):  # fmt: skip
            with self.subTest(name):
                page = self.client.get(reverse(name))
                self.assertContains(page, f'<h1 class="el-title" data-guide="page-title">{title}</h1>', html=True)
                crumbs = CRUMBS.search(page.content.decode()).group(1)
                self.assertIn(f'href="{reverse("admin:settings")}"', crumbs)
                self.assertNotIn(title, crumbs)
                self.assertContains(page, '<p class="el-ph-desc">', html=False)  # its one line

    def test_the_crumbs_are_a_list_whose_nearest_link_is_the_phones_back_link(self):
        crumbs = CRUMBS.search(self.client.get(reverse("admin:settings_notifications")).content.decode()).group(1)
        self.assertRegex(crumbs, r'^<ol>\s*<li class="is-phone"><a href="/[^"]*settings/"><svg class="el-ic el-crumb-back"')
        self.assertIn("Settings</a>", crumbs)

    def test_the_older_personal_address_goes_to_the_profile(self):
        response = self.client.get(reverse("admin:settings_personal"))
        self.assertRedirects(response, reverse("admin:settings_profile"), fetch_redirect_response=False)

    def test_the_index_links_each_personal_card_to_its_page(self):
        index = self.client.get(reverse("admin:settings"))
        for name in ("admin:settings_profile", "admin:settings_appearance", "admin:settings_notifications"):
            self.assertContains(index, f'href="{reverse(name)}"')
        self.assertEqual(str(index.context["sections"][0]["title"]), "Personal settings")

    def test_the_profile_asks_before_leaving_with_changes(self):
        page = self.client.get(reverse("admin:settings_profile"))
        self.assertContains(page, 'data-dirty-guard x-data="elDirtyForm"')
        self.assertContains(page, 'id="ui-leave-guard"')
        self.assertContains(page, "Leave settings")
        self.assertContains(page, "Leave without saving changes?")

    def test_a_name_saved_in_the_dialog_re_renders_its_section(self):
        profile = reverse("admin:settings_profile")
        edit = reverse("admin:settings_profile_edit", args=["user"])
        dialog = self.client.get(edit, HTTP_X_UI_CONTAINER="dialog")
        self.assertContains(dialog, "data-ui-frame")
        self.assertContains(dialog, "Edit user")
        saved = self.client.post(edit, {"first_name": "Ada", "last_name": ""}, HTTP_X_UI_CONTAINER="dialog", **HTMX)
        self.assertEqual(saved.status_code, 204)
        self.assertEqual(json.loads(saved["HX-Trigger"]), {"ui:saved": {"refresh": ["section-user", "ui-account"]}})
        again = self.client.get(profile, **htmx_to("section-user", profile))
        self.assertContains(again, 'id="section-user"')
        self.assertContains(again, "Ada")
        self.assertNotContains(again, "el-page-header")  # only the section
        self.assertContains(again, 'hx-swap-oob="beforeend"')  # and its toast, out of band
        self.assertContains(again, "Profile saved")

    def test_the_sidebars_account_shows_the_new_name_at_once(self):
        profile = reverse("admin:settings_profile")
        self.assertContains(self.client.get(profile), '<div class="el-acct" id="ui-account" x-data="elMenu">')
        self.client.post(reverse("admin:settings_profile_edit", args=["user"]), {"first_name": "Ada", "last_name": "L"},
                         HTTP_X_UI_CONTAINER="dialog", **HTMX)  # fmt: skip
        account = self.client.get(profile, **htmx_to("ui-account", profile))
        self.assertContains(account, '<div class="el-acct" id="ui-account" x-data="elMenu">')
        self.assertContains(account, "<b>Ada L</b>")
        self.assertNotContains(account, 'id="section-user"')  # the account alone
        self.assertNotContains(account, "el-page-header")
        self.assertNotContains(account, "Profile saved")  # the section's answer brings the toast, once


class InstantApplyTests(TestCase):
    def setUp(self):
        self.ada = _user("ada")
        self.client.force_login(self.ada)

    def apply(self, data, name="admin:settings_appearance_apply"):
        return self.client.post(reverse(name), data, **HTMX)

    def test_one_choice_changes_exactly_that_preference(self):
        preferences.save(self.ada, theme="light", density="compact", motion="reduced", language="")
        response = self.apply({"theme": "dark"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Saved")
        self.assertContains(response, 'hx-swap-oob="beforeend"')
        self.assertEqual(
            preferences.stored(self.ada),
            {"theme": "dark", "density": "compact", "motion": "reduced", "page_width": "", "language": "", "shortcuts": ""},
        )

    def test_page_width_is_centred_unless_the_person_wants_it_full(self):
        # Stripe's: a record (1440 px), the overview and settings (1280) sit in a centred box; Full width makes
        # every page as wide as a list (shell.css reads data-page-width on <html>).
        page = self.client.get(reverse("admin:settings_appearance"))
        centred = re.search(r'<input[^>]*name="page_width"[^>]*value="centred"[^>]*>', page.content.decode()).group()
        self.assertIn("checked", centred)  # nothing chosen: centred, as Stripe's
        self.assertNotContains(page, "data-page-width=")
        self.assertEqual(self.apply({"page_width": "full"}).status_code, 200)
        self.assertEqual(preferences.stored(self.ada)["page_width"], "full")
        self.assertContains(self.client.get(reverse("admin:settings_appearance")), 'data-page-width="full"')
        self.assertContains(self.apply({"page_width": "wide"}), "Couldn&#x27;t save", status_code=400)
        self.assertEqual(preferences.stored(self.ada)["page_width"], "full")

    def test_a_get_none_or_several_choices_or_a_wrong_one_change_nothing(self):
        self.assertEqual(self.client.get(reverse("admin:settings_appearance_apply")).status_code, 405)
        self.assertEqual(self.client.get(reverse("admin:settings_notifications_apply")).status_code, 405)
        for data in ({}, {"theme": "dark", "density": "compact"}, {"theme": "pink"}, {"colour": "red"}):
            with self.subTest(data):
                response = self.apply(data)
                self.assertContains(response, "Couldn&#x27;t save", status_code=400)
        self.assertEqual(preferences.stored(self.ada)["theme"], "")

    def test_a_new_language_loads_the_page_again_with_its_cookie(self):
        response = self.apply({"language": "de"})
        self.assertEqual(response["HX-Refresh"], "true")
        self.assertEqual(response.cookies["django_language"].value, "de")
        self.assertEqual(preferences.stored(self.ada)["language"], "de")

    def test_one_box_changes_exactly_that_box(self):
        name = "admin:settings_notifications_apply"
        self.assertEqual(self.apply({"update_email": ["", "on"]}, name).status_code, 200)
        prefs = {p.kind: (p.in_app, p.email) for p in NotificationPreference.objects.filter(user=self.ada)}
        self.assertEqual(prefs, {"action_required": (True, False), "update": (True, True)})
        self.apply({"update_in_app": [""]}, name)  # cleared: only the hidden "" is sent
        prefs = {p.kind: (p.in_app, p.email) for p in NotificationPreference.objects.filter(user=self.ada)}
        self.assertEqual(prefs["update"], (False, True))
        self.assertEqual(self.apply({"update_in_app": [""], "update_email": [""]}, name).status_code, 400)

    def test_the_pages_post_each_choice_alone(self):
        appearance = self.client.get(reverse("admin:settings_appearance"))
        apply = reverse("admin:settings_appearance_apply")
        for name in ("theme", "density", "motion", "page_width"):
            self.assertContains(appearance, f'hx-post="{apply}" hx-trigger="change" hx-params="{name}"')
        notifications = self.client.get(reverse("admin:settings_notifications"))
        self.assertContains(notifications, 'hx-params="update_email"')
        self.assertContains(notifications, '<input type="hidden" name="update_email" value="">', html=True)
        self.assertContains(appearance, "<noscript>")  # a Save without scripts


@override_settings(EMAIL_BACKEND=MAIL_BACKEND)
class GroupSectionTests(TestCase):
    def setUp(self):
        versions.forget_all()
        self.root = _user("root", is_superuser=True)
        self.client.force_login(self.root)
        MailSettings(host="smtp.example.com", username="relay", from_address="from@example.com").save()

    def save(self, section, **values):
        data = {"_section": section, **{f"mail-{name}": value for name, value in values.items()}}
        return self.client.post(group_page("mail"), data)

    def test_each_section_is_a_form_with_its_own_cancel_and_save(self):
        page = self.client.get(group_page("mail"))
        for number in (1, 2, 3):
            self.assertContains(page, f'<input type="hidden" name="_section" value="{number}">', html=True)
            self.assertContains(page, f'id="section-{number}"')
        self.assertContains(page, "data-dirty-cancel", count=3)
        self.assertContains(page, "data-dirty-save", count=6)  # each Save and its form's hx-disabled-elt
        self.assertNotContains(page, "el-set-foot")  # no page-wide Save bar
        self.assertContains(page, "Leave settings")

    def test_a_section_saves_only_its_fields(self):
        response = self.save(3, from_address="new@example.com")
        self.assertRedirects(response, group_page("mail"), fetch_redirect_response=False)
        mail = MailSettings.load()
        self.assertEqual(mail.from_address, "new@example.com")
        self.assertEqual((mail.host, mail.username), ("smtp.example.com", "relay"))  # other sections untouched
        event = AuditEvent.objects.filter(action="settings.changed").last()
        self.assertEqual(event.details["fields"], ["Sender address"])

    def test_a_sections_errors_show_only_there(self):
        response = self.save(1, enabled="on", host="", port="587", security="starttls")
        self.assertEqual(response.status_code, 400)
        sections = response.context["sections"]
        self.assertTrue(sections[0].failed)
        self.assertEqual([section.failed for section in sections[1:]], [False, False])
        self.assertFalse(sections[1].form.is_bound)
        self.assertContains(response, "Name the relay", count=1, status_code=400)
        self.assertContains(response, "Couldn't save", count=1, status_code=400)
        self.assertContains(response, "data-dirty-start", count=1, status_code=400)
        self.assertEqual(MailSettings.load().host, "smtp.example.com")

    def test_an_unknown_section_is_a_bad_request(self):
        for section in ("0", "4", "x"):
            with self.subTest(section):
                self.assertEqual(self.save(section, from_address="a@example.com").status_code, 400)
        self.assertEqual(MailSettings.load().from_address, "from@example.com")

    def test_by_htmx_a_section_gets_only_itself_back(self):
        page = group_page("mail")
        data = {"_section": "3", "mail-from_address": "x@example.com"}
        saved = self.client.post(page, data, **htmx_to("section-3", page))
        self.assertEqual(json.loads(saved["HX-Location"])["target"], "#section-3")
        again = self.client.get(page, **htmx_to("section-3", page))
        self.assertContains(again, 'id="section-3"')
        self.assertNotContains(again, 'id="section-1"')
        self.assertContains(again, "Mail saved.")  # the toast, out of band
        failed = self.client.post(page, {"_section": "1", "mail-enabled": "on", "mail-host": "", "mail-port": "587",
                                         "mail-security": "starttls"}, **htmx_to("section-1", page))  # fmt: skip
        self.assertContains(failed, "Name the relay", status_code=400)
        self.assertNotContains(failed, 'id="section-2"', status_code=400)

    def test_the_secret_stays_when_its_section_saves_without_it(self):
        self.save(2, username="relay", password="s3cret")
        self.save(2, username="relay2", password="")
        self.assertEqual((MailSettings.load().username, MailSettings.load().password), ("relay2", "s3cret"))

    def test_a_new_server_port_or_encryption_removes_the_password(self):
        relay = {"host": "smtp.example.com", "port": "587", "security": "starttls"}
        for changed in ({"host": "smtp.elsewhere.example"}, {"port": "2525"}, {"security": "none"}):
            with self.subTest(changed):
                self.save(1, **relay)
                self.save(2, username="relay", password="s3cret")
                self.save(1, **{**relay, **changed})
                self.assertEqual(MailSettings.load().password, "")
                event = AuditEvent.objects.filter(action="settings.changed").last()
                self.assertIn("Password", event.details["fields"])
                self.assertNotIn("s3cret", str(event.details))

    def test_the_password_stays_while_the_relay_stays(self):
        self.save(2, username="relay", password="s3cret")
        self.save(1, enabled="on", host="smtp.example.com", port="587", security="starttls")
        self.assertEqual((MailSettings.load().enabled, MailSettings.load().password), (True, "s3cret"))

    def test_a_save_that_moves_the_relay_keeps_a_password_it_types(self):
        self.save(2, username="relay", password="s3cret")
        whole_page = {"mail-host": "smtp.new.example", "mail-port": "465", "mail-security": "tls",
                      "mail-username": "relay", "mail-from_address": "from@example.com"}  # fmt: skip
        self.client.post(group_page("mail"), {**whole_page, "mail-password": "n3w"})
        self.assertEqual((MailSettings.load().host, MailSettings.load().password), ("smtp.new.example", "n3w"))
        self.client.post(group_page("mail"), {**whole_page, "mail-host": "smtp.other.example", "mail-password": ""})
        self.assertEqual((MailSettings.load().host, MailSettings.load().password), ("smtp.other.example", ""))


class ReadOnlyGroupTests(TestCase):
    def setUp(self):
        versions.forget_all()
        self.client.force_login(_user("reader", "view_generalsettings"))

    def test_a_reader_sees_disabled_controls_a_tooltip_and_the_callout(self):
        page = self.client.get(group_page("general"))
        self.assertContains(page, "You can view these settings. Ask an administrator to change them.")
        self.assertContains(page, 'data-tip="Ask an administrator to change this."', count=2)
        self.assertContains(page, 'name="general-site_name"')
        self.assertRegex(page.content.decode(), r'<input[^>]*name="general-site_name"[^>]*disabled')
        self.assertNotContains(page, "data-dirty-guard")
        self.assertNotContains(page, "data-dirty-save")
        self.assertNotContains(page, 'id="ui-leave-guard"')

    def test_a_readers_post_is_refused(self):
        response = self.client.post(group_page("general"), {"_section": "1", "general-site_name": "Mine"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(GeneralSettings.load().site_name, "")


@override_settings(EMAIL_BACKEND=MAIL_BACKEND)
class SearchPaletteTests(TestCase):
    def results(self, user, term):
        request = RequestFactory().get("/")
        request.user = user
        request.session = {}
        return {result.title: result for result in search.search_callback(request, term)}

    def test_settings_pages_are_go_to_results_as_breadcrumb_paths(self):
        root = _user("root", is_superuser=True)
        found = self.results(root, "relay")
        self.assertEqual(found["Settings › Mail"].link, group_page("mail"))
        self.assertEqual(str(found["Settings › Mail"].description), "Go to")
        self.assertIn("Settings › Appearance", self.results(root, "dark"))
        self.assertIn("Settings › General", self.results(root, "time zone"))

    def test_only_the_pages_the_person_may_open(self):
        reader = _user("reader", "view_generalsettings")
        found = self.results(reader, "settings")
        self.assertIn("Settings › General", found)
        self.assertIn("Settings › Personal details", found)
        self.assertNotIn("Settings › Mail", found)
        nobody = _user("staff")
        found = self.results(nobody, "settings")
        self.assertIn("Settings › Notifications", found)
        self.assertNotIn("Settings › General", found)
