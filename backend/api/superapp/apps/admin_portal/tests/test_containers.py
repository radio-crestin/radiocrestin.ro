"""Drawers and dialogs (ui/containers.py): the contract every view answers by, and the
admin's add, edit, section, quick-create, delete and archive views answering in them."""

import json
import re
from unittest import mock

from django.contrib.admin import helpers
from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import resolve, reverse

from ..audit.models import AuditEvent
from ..package import here
from ..ui import containers
from .urls_containers import containers_site, scripted_site

URLS = here(".tests.urls_containers")
DRAWER = {"HX-Request": "true", "X-UI-Container": "drawer"}
DIALOG = {"HX-Request": "true", "X-UI-Container": "dialog"}


def _user(name, **flags):
    return get_user_model().objects.create(username=name, email=f"{name}@example.com", is_active=True, **flags)


def _media(response):
    """The frame's widget media (frame.html): what containers.js loads before it shows the form."""
    body = response.content.decode()
    return body.split("<template data-ui-media>")[1].split("</template>")[0] if "data-ui-media" in body else ""


def _url(model, view, *args):
    app = "contenttypes" if model == "contenttype" else "auth"
    return reverse(f"containers_test:{app}_{model}_{view}", args=args)


class ContractTests(SimpleTestCase):
    def test_the_container_a_request_asks_for(self):
        factory = RequestFactory()
        self.assertEqual(containers.container_of(factory.get("/", headers={"X-UI-Container": "drawer"})), "drawer")
        self.assertEqual(containers.container_of(factory.get("/", headers={"X-UI-Container": "dialog"})), "dialog")
        self.assertEqual(containers.container_of(factory.get("/", headers={"X-UI-Container": "sheet"})), "")
        self.assertEqual(containers.container_of(factory.get("/")), "")

    def test_link_attributes(self):
        self.assertEqual(containers.opens("drawer"), {"data-ui-drawer": "", "data-no-prefetch": ""})
        self.assertEqual(containers.opens("dialog", "sm")["data-ui-size"], "sm")
        self.assertNotIn("data-ui-size", containers.opens("dialog", "huge"))
        with self.assertRaises(ValueError):
            containers.opens("popup")
        # The skeleton while its form loads (containers.js): a form's (`form_rows`), or so many plain rows of fields.
        self.assertEqual(containers.opens("dialog", rows=3)["data-ui-rows"], "1 1 1")
        self.assertEqual(containers.opens("drawer", rows="h 1 2.86")["data-ui-rows"], "h 1 2.86")
        self.assertNotIn("data-ui-rows", containers.opens("dialog"))

    def test_answers(self):
        saved = containers.saved()
        self.assertEqual((saved.status_code, json.loads(saved["HX-Trigger"])), (204, {"ui:saved": {}}))
        self.assertEqual(json.loads(containers.saved("ui-detail")["HX-Trigger"]), {"ui:saved": {"refresh": ["ui-detail"]}})
        group = Group(pk=7, name="Editors")
        created = containers.created(group)
        self.assertEqual(json.loads(created["HX-Trigger"]), {"ui:created": {"value": "7", "label": "Editors"}})
        went = containers.go("/portal/x/")
        self.assertEqual((went.status_code, went["HX-Redirect"]), (204, "/portal/x/"))

    def test_words(self):
        self.assertEqual(containers.section_slug("Billing information"), "billing-information")
        self.assertEqual(containers.lower_first("Billing information"), "billing information")
        self.assertEqual(containers.lower_first("VAT number"), "VAT number")
        self.assertEqual(containers.deleted_words({"groups": 1}, "groups"), "")
        self.assertEqual(
            containers.deleted_words({"groups": 1, "permissions": 3, "users": 1}, "groups"),
            "This also deletes 3 permissions and 1 user.",
        )

    def test_a_count_and_its_name_are_joined_as_the_language_does(self):
        # Romanian puts "de" between 20 or more and the name ("20 de stații", "3 stații"): ngettext, by the count.
        def romanian(singular, plural, count):
            many = count % 100 >= 20 or count % 100 == 0
            return "%(count)s de %(name)s" if many else singular if count == 1 else plural

        with mock.patch.object(containers, "ngettext", side_effect=romanian) as said:
            words = containers.deleted_words({"stații": 21, "fluxuri": 3}, "stații")
        self.assertEqual(words, "This also deletes 20 de stații and 3 fluxuri.")
        phrase = ("%(count)s %(name)s", "%(count)s %(name)s")
        self.assertEqual([c.args for c in said.call_args_list], [(*phrase, 20), (*phrase, 3)])


@override_settings(ROOT_URLCONF=URLS)
class AddTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("boss", is_staff=True, is_superuser=True))

    def test_the_drawer_shows_the_add_form(self):
        response = self.client.get(_url("group", "add"), headers=DRAWER)
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertTrue(body.lstrip().startswith('<div class="el-c" data-ui-frame'))
        self.assertIn('<h2 class="el-c-title" data-ui-title>Add group</h2>', body)
        self.assertIn("<span>Add group</span>", body)  # the primary repeats the title
        self.assertIn("data-dirty-guard", body)
        self.assertIn('<summary class="el-fdisc"><span>Access</span>', body)  # the collapsed fieldset
        self.assertIn('<span class="el-ff-opt">Optional</span>', body)  # the phone's chip on an optional field
        self.assertNotIn("<details class=\"el-fsec el-fsec-disc\" open", body)  # closed on an add form
        self.assertNotIn("_continue", body)  # no "Save and continue" / "Save and add another"
        self.assertEqual(re.findall(r"\s(on[a-z]+)=[\"']", body), [])  # no inline handlers (CSP)

    def test_errors_come_back_in_the_drawer(self):
        response = self.client.post(_url("group", "add"), {"name": "", **_members(0)}, headers=DRAWER)
        self.assertEqual(response.status_code, 422)
        body = response.content.decode()
        self.assertIn('aria-invalid="true"', body)
        self.assertIn('aria-describedby="id_name_error"', body)
        self.assertIn("Name is required.", body)
        self.assertIn("data-dirty-start", body)

    def test_after_create_the_new_records_page(self):
        response = self.client.post(_url("group", "add"), {"name": "Writers", "_save": "1", **_members(0)}, headers=DRAWER)
        group = Group.objects.get(name="Writers")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response["HX-Redirect"], _url("group", "change", group.pk))
        self.assertTrue(LogEntry.objects.filter(object_id=str(group.pk), action_flag=ADDITION).exists())
        self.assertNotIn("messages", response.cookies)  # the page is the confirmation: no toast

    def test_a_parents_plus_locks_its_foreign_key(self):
        kind = ContentType.objects.get_for_model(Group)
        url = _url("permission", "add") + f"?content_type={kind.pk}"
        body = self.client.get(url, headers=DRAWER).content.decode()
        self.assertIn('class="el-flocked"', body)
        self.assertIn(str(kind), body)
        self.assertNotIn('name="content_type"', body)  # locked: no input to change it
        response = self.client.post(url, {"name": "Can audit groups", "codename": "audit_group"}, headers=DRAWER)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(json.loads(response["HX-Trigger"]), {"ui:saved": {}})  # it appears on its parent's page
        self.assertEqual(Permission.objects.get(codename="audit_group").content_type, kind)

    def test_a_picker_offers_to_add_and_the_dialog_selects_the_new_record(self):
        body = self.client.get(_url("permission", "add"), headers=DRAWER).content.decode()
        self.assertIn(f'data-quick-add="{_url("contenttype", "add")}"', body)
        self.assertNotIn("_popup=1", body)  # none of Django's popup windows in a drawer
        self.assertIn("data-quick-add-words=", body)
        url = _url("contenttype", "add") + "?_quick=shop"
        dialog = self.client.get(url, headers=DIALOG).content.decode()
        self.assertIn('value="shop"', dialog)  # the typed text in the first text field
        self.assertRegex(dialog, r'<input[^>]*name="model"[^>]*data-autofocus')  # the cursor in the next one
        self.assertNotIn("data-inline=", dialog)
        response = self.client.post(url, {"app_label": "shop", "model": "basket"}, headers=DIALOG)
        made = ContentType.objects.get(app_label="shop", model="basket")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(json.loads(response["HX-Trigger"]), {"ui:created": {"value": str(made.pk), "label": str(made)}})

    def test_quick_create_answers_only_with_an_allowed_concrete_key(self):
        # Django's view checks the POST's _to_field when there is one; the answer must not trust the URL's.
        url = _url("user", "add") + "?_quick=Jane&_to_field=password"
        data = {"username": "jane", "email": "jane@example.com", "is_active": "on",
                "date_joined_0": "2026-01-01", "date_joined_1": "00:00:00", "_to_field": "id"}  # fmt: skip
        response = self.client.post(url, data, headers=DIALOG)
        jane = get_user_model().objects.get(username="jane")
        self.assertEqual(json.loads(response["HX-Trigger"])["ui:created"]["value"], str(jane.pk))
        self.assertNotIn("password", response["HX-Trigger"])
        for name in ("password", "is_superuser", "get_full_name", "groups", "nothing"):
            with self.subTest(to_field=name):
                person = _user(f"p-{name}")
                request = RequestFactory().post(f"/?_to_field={name}", {})
                request.user = get_user_model().objects.get(username="boss")
                admin = containers_site._registry[get_user_model()]
                self.assertIsNone(admin._ui_picked_value(request, person))

    def test_first_and_last_name_split_the_typed_text(self):
        url = _url("user", "add") + "?_quick=Jane%20van%20Diaz"
        initial = self.client.get(url, headers=DIALOG).context["adminform"].form.initial
        self.assertEqual((initial["first_name"], initial["last_name"]), ("Jane", "van Diaz"))

    def test_without_a_container_the_add_form_is_a_page(self):
        response = self.client.get(_url("group", "add"))
        self.assertContains(response, "<html")
        self.assertContains(response, 'class="el-card el-c-page"')

    def test_dates_are_the_browsers_own_fields_in_the_drawer(self):
        url = reverse("scripted_test:auth_user_add")
        body = self.client.get(url, headers=DRAWER).content.decode()
        self.assertIn('<input type="date" name="date_joined_0"', body)
        self.assertIn('<input type="time" name="date_joined_1"', body)
        self.assertNotIn("DateTimeShortcuts", body)
        data = {"username": "jane", "date_joined_0": "2026-03-01", "date_joined_1": "09:30"}
        self.assertEqual(self.client.post(url, data, headers=DRAWER).status_code, 204)
        joined = get_user_model().objects.get(username="jane").date_joined
        self.assertEqual((joined.year, joined.month, joined.day, joined.minute), (2026, 3, 1, 30))

    def test_a_time_keeps_its_seconds(self):
        from datetime import time

        from ..components.inputs import TimeInput

        self.assertEqual(TimeInput().format_value(time(9, 30)), "09:30")
        self.assertEqual(TimeInput().format_value(time(9, 30, 15)), "09:30:15")
        self.assertIn('step="1"', TimeInput().render("t", time(9, 30, 15)))

    def test_a_form_whose_widgets_bring_scripts_opens_in_its_container(self):
        url = reverse("scripted_test:auth_group_add")
        response = self.client.get(url, headers=DRAWER)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-ui-frame")
        self.assertIn('<script src="/static/shop/widget.js"></script>', _media(response))


@override_settings(ROOT_URLCONF=URLS)
class EditTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("boss", is_staff=True, is_superuser=True))
        self.group = Group.objects.create(name="Editors")
        self.member = _user("ava")
        self.member.groups.add(self.group)

    def _edit(self, **query):
        params = "&".join(f"{k}={v}" for k, v in (query or {"_edit": "1"}).items())
        return f"{_url('group', 'change', self.group.pk)}?{params}"

    def test_the_drawer_shows_the_whole_form_with_its_inline_as_rows(self):
        body = self.client.get(self._edit(), headers=DRAWER).content.decode()
        self.assertIn("data-ui-title>Edit group</h2>", body)
        self.assertIn("<span>Update group</span>", body)
        self.assertIn('<details class="el-fsec el-fsec-disc">', body)  # closed, as in Django's admin
        self.assertIn('data-inline="', body)
        self.assertIn(f">{self.member}</span>", body)  # the member's summary row
        self.assertIn("__prefix__", body)  # the template of a new row

    def test_a_save_closes_and_the_page_shows_it(self):
        url = self._edit()
        data = {"name": "Chief editors", "_save": "1", **_members(1, self.group, self.member)}
        response = self.client.post(url, data, headers=DRAWER)
        self.assertEqual(response.status_code, 204, response.content[:400])
        self.assertEqual(json.loads(response["HX-Trigger"]), {"ui:saved": {}})
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "Chief editors")
        self.assertTrue(LogEntry.objects.filter(object_id=str(self.group.pk), action_flag=CHANGE).exists())

    def test_a_toast_says_it_saved(self):
        # The record page's #ui-detail loads itself again on ui:saved and brings the toast out of band (ui/htmx.py),
        # a polite status; saved as a page, it is Django's own message on the record's page instead.
        for url, headers in ((self._edit(), DRAWER), (self._edit(_fieldset="group"), DIALOG)):
            with self.subTest(url):
                data = {"name": "Chief editors", **_members(1, self.group, self.member)}
                self.assertEqual(self.client.post(url, data, headers=headers).status_code, 204)
                detail = {"HX-Request": "true", "HX-Target": "ui-detail"}
                region = self.client.get(_url("group", "change", self.group.pk), headers=detail).content.decode()
                toasts = region.split('<div id="ui-toasts" hx-swap-oob="beforeend">')[1]
                toast = r'^<div class="el-toast" data-ui-toast role="status">.*<span>Changes saved</span>'
                self.assertRegex(toasts, toast)
                self.assertEqual(region.count("Changes saved"), 1)
        self.client.post(self._edit(), {"name": "Copy desk", **_members(1, self.group, self.member)})
        page = self.client.get(_url("group", "change", self.group.pk)).content.decode()
        self.assertNotIn("Changes saved", page)

    def test_an_inline_row_added_in_the_drawer_saves_with_it(self):
        other = _user("liam")
        data = {"name": "Editors", **_members(2, self.group, self.member, extra=[other])}
        self.assertEqual(self.client.post(self._edit(), data, headers=DRAWER).status_code, 204)
        self.assertEqual(set(self.group.user_set.values_list("username", flat=True)), {"ava", "liam"})

    def test_a_section_edits_just_its_fields_in_a_dialog(self):
        url = self._edit(_fieldset="access")
        body = self.client.get(url, headers=DIALOG).content.decode()
        self.assertIn("data-ui-title>Edit access</h2>", body)
        self.assertIn("<span>Save</span>", body)  # a part of the record, saved in place (the whole: "Update group")
        self.assertIn('name="permissions"', body)
        self.assertNotIn('name="name"', body)
        self.assertNotIn("data-inline=", body)  # a dialog has no inlines
        permission = Permission.objects.first()
        response = self.client.post(url, {"permissions": [permission.pk]}, headers=DIALOG)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(list(self.group.permissions.all()), [permission])
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "Editors")

    def test_a_section_keeps_only_the_prepopulated_fields_it_holds(self):
        # A username filled from the first name: the "Name" section holds the source only, "Account" the field only;
        # neither may name what its form doesn't have (Django's AdminForm fails on it). The whole form keeps it.
        admin = containers_site._registry[get_user_model()]
        filled = {"username": ("first_name",), "email": ("username",)}
        user = _url("user", "change", self.member.pk)
        with mock.patch.object(type(admin), "prepopulated_fields", filled):
            for query, kept in (("?_fieldset=name", {}), ("?_fieldset=account", {"email": ("username",)}),
                                ("?_edit=1", filled)):  # fmt: skip
                with self.subTest(query):
                    self.assertEqual(self.client.get(user + query, headers=DIALOG).status_code, 200)
                    request = RequestFactory().get(user + query)
                    request.user = get_user_model().objects.get(username="boss")
                    self.assertEqual(admin.get_prepopulated_fields(request, self.member), kept)

    def test_an_unknown_section_is_not_found(self):
        self.assertEqual(self.client.get(self._edit(_fieldset="nothing"), headers=DIALOG).status_code, 404)

    def test_read_only_fields_are_a_locked_strip(self):
        url = _url("user", "change", self.member.pk) + "?_edit=1"
        body = self.client.get(url, headers=DRAWER).content.decode()
        self.assertIn('class="el-flocked"', body)
        self.assertIn("<dt>Date joined</dt>", body)
        self.assertIn('class="el-fline" data-cols="2"', body)  # first and last name side by side

    def test_without_a_container_the_edit_form_is_a_page_that_saves_back_to_the_record(self):
        url = self._edit()
        self.assertContains(self.client.get(url), 'class="el-card el-c-page"')
        response = self.client.post(url, {"name": "Copy desk", **_members(1, self.group, self.member)})
        self.assertRedirects(response, _url("group", "change", self.group.pk), fetch_redirect_response=False)

    def test_only_who_may_change_it(self):
        self.client.force_login(_user("viewer", is_staff=True))
        self.assertEqual(self.client.get(self._edit(), headers=DRAWER).status_code, 403)
        self.assertEqual(self.client.get(_url("group", "add"), headers=DRAWER).status_code, 403)

    def test_permission_first_and_a_hidden_record_answers_as_a_missing_one(self):
        # Whoever may not gets Django's own answer before the record's inlines or form are looked at, and a record
        # they may not see answers exactly as one that isn't there, even where the form would open as a page.
        self.client.force_login(_user("viewer", is_staff=True))
        admin = type(containers_site._registry[Group])
        missing = _url("group", "change", 987654) + "?_edit=1"
        with mock.patch.object(admin, "_ui_inlines_need_page", side_effect=AssertionError("built")), \
                mock.patch.object(admin, "ui_edit_in_page", True):  # fmt: skip
            for url in (self._edit(), missing, self._edit(_fieldset="group")):
                with self.subTest(url):
                    response = self.client.get(url, headers=DRAWER)
                    self.assertEqual(response.status_code, 403)
                    self.assertFalse(response.has_header("HX-Redirect"))
            self.assertEqual(self.client.get(_url("group", "add"), headers=DRAWER).status_code, 403)
        modal = {"HX-Request": "true", "HX-Target": "modal-content"}  # Unfold's add dialog
        with mock.patch.object(admin, "_ui_add_scripts", side_effect=AssertionError("built")):
            self.assertEqual(self.client.get(_url("group", "add"), headers=modal).status_code, 403)

    def test_a_dialog_costs_less_than_the_record_page(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as page:
            self.client.get(_url("group", "change", self.group.pk))
        with CaptureQueriesContext(connection) as dialog:
            self.client.get(self._edit(_fieldset="group"), headers=DIALOG)
        self.assertLess(len(dialog), len(page))


@override_settings(ROOT_URLCONF=URLS)
class DeleteAndArchiveTests(TestCase):
    def setUp(self):
        self.boss = _user("boss", is_staff=True, is_superuser=True)
        self.client.force_login(self.boss)

    def test_delete_asks_in_a_small_dialog_then_goes_to_the_list(self):
        group = Group.objects.create(name="Editors")
        url = _url("group", "delete", group.pk)
        body = self.client.get(url, headers=DIALOG).content.decode()
        self.assertIn('data-ui-size="sm"', body)
        self.assertIn("Delete group Editors?", body)
        self.assertIn("This can't be undone.", body)
        self.assertIn("el-btn-danger", body)
        response = self.client.post(url, {"post": "yes"}, headers=DIALOG)
        self.assertEqual((response.status_code, response["HX-Redirect"]), (204, _url("group", "changelist")))
        self.assertFalse(Group.objects.filter(pk=group.pk).exists())

    def test_archive_and_unarchive(self):
        person = _user("ava")
        url = _url("user", "archive", person.pk)
        body = self.client.get(url, headers=DIALOG).content.decode()
        self.assertIn("Archive user ava?", body)
        self.assertIn("Archived people can&#x27;t sign in.", body)
        self.assertIn("el-btn-primary", body)  # it can be undone: not red
        response = self.client.post(url, headers=DIALOG)
        self.assertEqual(json.loads(response["HX-Trigger"]), {"ui:saved": {}})
        person.refresh_from_db()
        self.assertFalse(person.is_active)
        self.assertIn("Unarchive user ava?", self.client.get(url, headers=DIALOG).content.decode())
        self.client.post(url, headers=DIALOG)
        person.refresh_from_db()
        self.assertTrue(person.is_active)

    def test_archive_and_unarchive_are_audited(self):
        person = _user("ava")
        url = _url("user", "archive", person.pk)
        self.client.post(url)  # the page
        self.client.post(url, headers=DIALOG)
        entries = AuditEvent.objects.filter(object_type="auth.user", object_id=str(person.pk)).order_by("id")
        self.assertEqual(
            [(e.action, e.actor, e.details.get("summary")) for e in entries],
            [("auth.user.change", self.boss, "Archived."), ("auth.user.change", self.boss, "Unarchived.")],
        )

    def test_a_save_that_changed_nothing_is_not_audited(self):
        person = _user("ava")
        model_admin = containers_site._registry[get_user_model()]
        request = RequestFactory().post("/")
        request.user = self.boss
        for message in ([], "", "  "):
            model_admin.log_change(request, person, message)
        self.assertFalse(AuditEvent.objects.filter(object_type="auth.user").exists())

    def test_archive_and_delete_ask_permission_first(self):
        # Archive: whoever may not change users gets 403 for a record that is there and for one that isn't; delete
        # reads what keeps the record only for whoever may delete it.
        person = _user("ava")
        self.client.force_login(_user("viewer", is_staff=True))
        for pk in (person.pk, 987654):
            with self.subTest(pk):
                self.assertEqual(self.client.get(_url("user", "archive", pk), headers=DIALOG).status_code, 403)
        with mock.patch(here(".ui.containers.delete_blocked"), return_value="") as read:
            response = self.client.post(_url("user", "delete", person.pk), {"post": "yes"}, headers=DIALOG)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(read.called)
        self.client.force_login(self.boss)
        self.assertEqual(self.client.get(_url("user", "archive", 987654), headers=DIALOG).status_code, 404)

    def test_a_record_in_use_can_only_be_archived(self):
        person = _user("ava")
        LogEntry.objects.create(user=person, action_flag=ADDITION, object_repr="x")
        url = _url("user", "delete", person.pk)
        body = self.client.get(url, headers=DIALOG).content.decode()
        self.assertIn("Users that are in use can only be archived.", body)
        self.assertIn(_url("user", "archive", person.pk), body)
        self.assertNotIn("el-btn-danger", body)
        self.assertEqual(self.client.post(url, {"post": "yes"}, headers=DIALOG).status_code, 403)
        self.assertTrue(get_user_model().objects.filter(pk=person.pk).exists())

    def test_delete_selected_keeps_a_record_in_use_too(self):
        person, unused = _user("ava"), _user("ben")
        LogEntry.objects.create(user=person, action_flag=ADDITION, object_repr="x")
        chosen = {"action": "delete_selected", helpers.ACTION_CHECKBOX_NAME: [person.pk, unused.pk], "post": "yes"}
        response = self.client.post(_url("user", "changelist"), chosen)
        self.assertContains(response, "Users that are in use can only be archived.")
        self.assertEqual(set(get_user_model().objects.filter(pk__in=[person.pk, unused.pk])), {person, unused})
        self.assertTrue(LogEntry.objects.filter(user=person).exists())


def _members(count, group=None, *members, extra=()):
    """The members inline's management form and rows (existing members first, then new ones)."""
    prefix = "User_groups"  # Django's default prefix for the through model's inline
    data = {f"{prefix}-TOTAL_FORMS": str(count), f"{prefix}-INITIAL_FORMS": str(len(members)),
            f"{prefix}-MIN_NUM_FORMS": "0", f"{prefix}-MAX_NUM_FORMS": "1000"}  # fmt: skip
    through = get_user_model().groups.through
    for index, member in enumerate(members):
        row = through.objects.get(group=group, user=member)
        data.update({f"{prefix}-{index}-id": str(row.pk), f"{prefix}-{index}-user": str(member.pk),
                     f"{prefix}-{index}-group": str(group.pk)})  # fmt: skip
    for offset, person in enumerate(extra, start=len(members)):
        data.update({f"{prefix}-{offset}-user": str(person.pk), f"{prefix}-{offset}-group": str(group.pk) if group else ""})
    return data


@override_settings(ROOT_URLCONF=URLS)
class DrawerInTheAddressTests(TestCase):
    """`?drawer=<path>` is the page's state (containers.js reopens it): a change list neither reads it as a lookup
    (Django would redirect to ?e=1) nor carries it into its own links."""

    def setUp(self):
        self.client.force_login(_user("boss", is_staff=True, is_superuser=True))
        Group.objects.create(name="Editors")
        Group.objects.create(name="Writers")
        self.drawer = "drawer=" + _url("group", "add").replace("/", "%2F")

    def _list(self, site, query):
        return self.client.get(reverse(f"{site}:auth_group_changelist") + "?" + query)

    def test_the_themes_list_and_djangos_ignore_it(self):
        for site in ("containers_test", "scripted_test"):
            with self.subTest(site=site):
                response = self._list(site, f"q=Edit&{self.drawer}")
                self.assertEqual(response.status_code, 200)  # not a redirect to ?e=1
                cl = response.context["cl"]
                self.assertEqual([group.name for group in cl.result_list], ["Editors"])  # the search still applies
                self.assertEqual(cl.get_query_string({"p": 2}), "?p=2&q=Edit")  # pages
                self.assertEqual(cl.get_query_string({"o": "1"}), "?o=1&q=Edit")  # sorting
                self.assertNotIn('name="drawer"', response.content.decode())  # the search form's hidden fields

    def test_a_form_goes_back_to_the_list_without_the_drawer(self):
        admin = containers_site._registry[Group]
        request = RequestFactory().get(reverse("containers_test:auth_group_changelist") + f"?q=Edit&{self.drawer}")
        request.resolver_match = resolve(reverse("containers_test:auth_group_changelist"))
        request.user = get_user_model().objects.get(username="boss")
        self.assertEqual(admin.get_preserved_filters(request), "_changelist_filters=q%3DEdit")


class SavedDrawerScriptTests(SimpleTestCase):
    """A drawer's save that reloads the page (a list: no region to load again) takes the drawer out of the address at
    once, before the reload: Back over its entry (history.back, asynchronous) used to come after the reload, which
    opened the drawer again from the address (containers.js, checked in the built ui.js)."""

    def setUp(self):
        from .test_shell_layout import THEME  # noqa: PLC0415

        self.js = (THEME / "ui.js").read_text(encoding="utf-8")

    def test_the_drawer_leaves_the_address_before_the_page_reloads(self):
        start = re.search(r"saved\(\w+\)\{", self.js).start()
        saved = self.js[start : self.js.index("created(", start)]  # Container.saved, up to the next method
        drop, close, reload = (saved.index(word) for word in ("this.dropAddress()", "this.close(", "location.reload()"))
        self.assertLess(drop, close)  # at once, before the drawer closes
        self.assertLess(close, reload)
        self.assertRegex(saved, r"this\.close\(\{refocus:!1,history:!\w+\}\)")  # and no Back over its entry then

    def test_its_entry_becomes_the_pages_own_address(self):
        drop = re.search(r"dropAddress\(\)\{.*?replaceState\([^)]*\)\)", self.js).group(0)
        self.assertIn("this.pushed=!1", drop)  # Back from it is the page's, as before the drawer opened
        self.assertRegex(drop, r"delete \w+\.uiDrawer")
        self.assertRegex(drop, r'replaceState\(\w+,"",\w+\(\)\)')  # the address without ?drawer=


@override_settings(ROOT_URLCONF=URLS)
class FinalSizeTests(TestCase):
    """A container opens at about its form's size, over a skeleton of it (containers.js): the record page's openers
    say how many rows of fields their form has, for the first time it opens."""

    def setUp(self):
        self.client.force_login(_user("boss", is_staff=True, is_superuser=True))
        self.person = _user("jane")

    def test_the_pencils_and_edit_say_their_forms_skeleton(self):
        url = _url("user", "change", self.person.pk)
        body = self.client.get(url).content.decode()
        # Account: the date joined (read-only) in the locked strip, then its fields; Name: first and last side by side,
        # one row (one under the other on a phone); a section's dialog has no heading: its title says it.
        account = re.search(rf'href="{re.escape(url)}\?_fieldset=account" data-ui-dialog data-ui-rows="([^"]+)"', body)
        self.assertRegex(account.group(1), r"^l1 [\d. /]+$")
        self.assertIn(f'href="{url}?_fieldset=name" data-ui-dialog data-ui-rows="1/1.94"', body)
        # Edit: the whole form in the drawer, each section under its heading, the second after a divider.
        whole = account.group(1).replace("l1 ", "l1 h ", 1) + " s h 1/1.94"
        self.assertRegex(body, rf'href="{re.escape(url)}\?_edit=1"[^>]* data-ui-rows="{re.escape(whole)}"')
        # Delete asks in a small dialog: its title names the record (it wraps as the dialog's will), one line of text.
        self.assertRegex(body, rf'href="{re.escape(_url("user", "delete", self.person.pk))}"[^>]* '
                               rf'data-ui-title="Delete user {self.person}\?" data-ui-rows="0.5"')


class SkeletonTests(SimpleTestCase):
    """A form's skeleton while it loads (ui/containers.py skeleton, SKELETON_PX): its parts from the top, each row of
    fields as tall as forms.css draws it, in rows of a plain field (72 px), wide and on a phone."""

    def word(self, *formfields, value=None):
        return containers._row_word([containers.field_height(formfield, value) for formfield in formfields])

    def test_each_widget_weighs_its_height(self):
        from django import forms  # noqa: PLC0415
        from django.contrib.admin.widgets import FilteredSelectMultiple  # noqa: PLC0415

        from ..widgets.rich_text import RichTextWidget  # noqa: PLC0415

        self.assertEqual(self.word(forms.CharField()), "1")  # a 20 px label line, 4 px, 32 px, 16 px to the next
        self.assertEqual(self.word(forms.CharField(), forms.CharField()), "1/1.94")  # side by side; stacked
        self.assertEqual(self.word(forms.BooleanField()), "0.5")  # beside its label
        self.assertEqual(self.word(forms.FileField()), "1.06")
        self.assertEqual(self.word(forms.SplitDateTimeField()), "1.03")
        self.assertEqual(self.word(forms.CharField(widget=RichTextWidget())), "2.86")  # Trix's toolbar and 3 lines
        two_box = forms.MultipleChoiceField(widget=FilteredSelectMultiple("tags", is_stacked=False))
        self.assertEqual(self.word(two_box), "5.14/9.71")  # side by side; a phone stacks its lists
        # A text area grows with its text, 52 to 240 px; a help text adds its lines.
        self.assertEqual(self.word(forms.CharField(widget=forms.Textarea)), "1.28")
        self.assertEqual(self.word(forms.CharField(widget=forms.Textarea), value="line\n" * 4), "1.83")
        self.assertEqual(self.word(forms.CharField(widget=forms.Textarea), value="line\n" * 40), "3.89")
        self.assertEqual(self.word(forms.CharField(help_text="A short help.")), "1.28")

    def test_a_widget_of_a_projects_own_says_its_height(self):
        from django import forms  # noqa: PLC0415
        from django.contrib.admin.widgets import RelatedFieldWidgetWrapper  # noqa: PLC0415

        class Boxes(forms.CheckboxSelectMultiple):  # a box and its hint a choice: 43 px each, 46 on a phone
            @property
            def skeleton_px(self):
                return 43 * len(self.choices), 46 * len(self.choices)

        class Number(forms.TextInput):
            skeleton_px = 62  # the number and its box under it, the same on a phone

        class Switch(forms.CheckboxInput):
            skeleton_px = (40, 40)  # beside its label: no label line

        boxes = forms.MultipleChoiceField(choices=[("a", "A"), ("b", "B"), ("c", "C")], widget=Boxes)
        self.assertEqual(containers.field_height(boxes), (24 + 129, 24 + 138))  # its label line, then its own height
        self.assertEqual(self.word(boxes), "2.35/2.47")
        self.assertEqual(containers.field_height(forms.CharField(widget=Number, help_text="Shown to listeners.")),
                         (24 + 62 + 20, 24 + 62 + 20))  # and its help  # fmt: skip
        self.assertEqual(containers.field_height(forms.BooleanField(widget=Switch)), (40, 40))
        site = mock.Mock(name="site")
        wrapped = forms.ModelChoiceField(queryset=ContentType.objects.none(), widget=RelatedFieldWidgetWrapper(
            Number(), Permission._meta.get_field("content_type").remote_field, site))  # fmt: skip
        self.assertEqual(containers.field_height(wrapped), (86, 86))  # inside Django's related-field wrapper

    def test_a_height_said_wrong_is_logged_and_the_kinds_used(self):
        from django import forms  # noqa: PLC0415

        def said(value):
            return type("Said", (forms.TextInput,), {"skeleton_px": value})

        class Broken(forms.TextInput):
            @property
            def skeleton_px(self):
                raise KeyError("kind")

        for wrong in ("62", -1, 2001, float("nan"), float("inf"), True, (62,), (62, 62, 62), [62, "x"], {"wide": 62}):
            with self.subTest(wrong=wrong), self.assertLogs(containers.__name__, "WARNING") as logged:
                self.assertEqual(containers.field_height(forms.CharField(widget=said(wrong))), (56, 56))  # a box's
                self.assertIn("Said.skeleton_px must be px", logged.output[0])
        with self.assertLogs(containers.__name__, "WARNING") as logged:
            self.assertEqual(containers.field_height(forms.CharField(widget=Broken)), (56, 56))
        self.assertIn("Broken.skeleton_px failed", logged.output[0])
        self.assertEqual(containers.field_height(forms.CharField(widget=said([0, 1999.6]))), (24, 2024))  # in px
        with self.assertNoLogs(containers.__name__):
            self.assertEqual(containers.field_height(forms.CharField(widget=said(None))), (56, 56))  # says none

    def test_the_markdown_editor_says_its_height(self):
        # Its toolbar (two rows on a phone), the editor at its least height and the status bar: 363 / 393 px measured.
        from pathlib import Path  # noqa: PLC0415

        from django import forms  # noqa: PLC0415

        from ..widgets import MarkdownEditorWidget  # noqa: PLC0415

        self.assertEqual(containers.field_height(forms.CharField(widget=MarkdownEditorWidget())), (363, 393))
        short = forms.CharField(widget=MarkdownEditorWidget(attrs={"rows": 4}))
        self.assertEqual(containers.field_height(short), (24 + 49 + 112 + 55, 24 + 79 + 112 + 55))  # at least 8em
        script = Path(__file__).resolve().parent.parent / "static/admin_portal/js/markdown_editor.js"
        self.assertIn('minHeight: Math.max(rows * 1.4, 8) + "em"', script.read_text(encoding="utf-8"))  # as it says

    def test_a_list_whose_add_form_says_a_height_wrong_still_shows(self):
        from django import forms  # noqa: PLC0415

        class Wrong(forms.TextInput):
            skeleton_px = "tall"

        admin = mock.Mock(get_fieldsets=mock.Mock(return_value=[(None, {"fields": ("name",)})]),
                          get_form=mock.Mock(return_value=type("Form", (forms.Form,), {
                              "name": forms.CharField(widget=Wrong)})),
                          get_readonly_fields=mock.Mock(return_value=()))  # fmt: skip
        with self.assertLogs(containers.__name__, "WARNING"):
            self.assertEqual(containers.form_rows(admin, RequestFactory().get("/")), "1")  # a plain field's row

    def test_the_parts_of_a_form(self):
        from django import forms  # noqa: PLC0415

        fields = {name: forms.CharField() for name in ("name", "email", "first", "last", "notes")}
        fields["code"] = forms.CharField(disabled=True)
        fields["token"] = forms.CharField(widget=forms.HiddenInput)
        fieldsets = [
            (None, {"fields": ("name", "code", "token", "created")}),
            ("Contact", {"fields": ("email", ("first", "last"))}),
            ("More", {"fields": ("notes",), "classes": ("collapse",)}),
        ]
        # The read-only and the disabled in the strip on top, the hidden nowhere; a named section under its heading;
        # a collapsed one closed; each after a divider.
        self.assertEqual(containers.skeleton(fieldsets, fields, readonly=("created",)), "l2 1 s h 1 1/1.94 s d")
        # A new record's read-only fields don't show; a section's own dialog has no heading; `locked` is held.
        self.assertEqual(containers.skeleton(fieldsets[:2], fields, readonly=("created",), add=True, titled=False,
                                             locked=("email",)), "l2 1 s 1/1.94")  # fmt: skip
        self.assertEqual(containers.text_rows("This can't be undone."), "0.5")

    def test_a_form_that_cant_be_built_has_the_plain_skeleton(self):
        # A list's add form nobody could open (fields it can't have) leaves the list as it was: no hint, no error.
        from django.core.exceptions import FieldError  # noqa: PLC0415

        admin = mock.Mock(get_fieldsets=mock.Mock(return_value=[(None, {"fields": ("action_time",)})]),
                          get_form=mock.Mock(side_effect=FieldError("'action_time' cannot be specified")))  # fmt: skip
        self.assertEqual(containers.form_rows(admin, RequestFactory().get("/")), "")

    def test_containers_js_reads_every_word(self):
        from .test_shell_layout import THEME  # noqa: PLC0415

        js = (THEME / "ui.js").read_text(encoding="utf-8")
        start = js.index("/^(s|h|d|l") + 1
        words = re.compile(js[start : js.index(")$/", start) + 2])  # containers.js PART
        for word in "l2 1 s h 1/1.94 d 5.14/9.71 0.5 2.86 1.28".split():
            with self.subTest(word):
                self.assertRegex(word, words)
        self.assertNotRegex("<b>", words)


class FinalSizeScriptTests(SimpleTestCase):
    """What containers.js keeps of a form between opens (checked in the built ui.js and ui.css): its shape only, under
    an address without anything typed, a bounded number of them, and no transition with reduced motion."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from .test_shell_layout import THEME  # noqa: PLC0415

        cls.js = (THEME / "ui.js").read_text(encoding="utf-8")
        cls.css = (THEME / "ui.css").read_text(encoding="utf-8")

    def test_only_a_forms_shape_is_kept(self):
        kept = re.search(r'([\w$]+)="ui-container-shapes",([\w$]+)=(\d+)', self.js)
        self.assertLessEqual(int(kept.group(3)), 100)  # at most so many forms, the oldest go first
        storage, most = kept.group(1), kept.group(2)
        self.assertRegex(self.js, rf"\.slice\(0,Math\.max\(0,[\w$]+\.length-{re.escape(most)}\)\)\.forEach\(")
        self.assertEqual(self.js.count(f"sessionStorage.setItem({storage},"), 1)
        # What is remembered: a height, the form's parts, a width and a body's kind; never a value of the form.
        shape = r"\{h:this\.fits\?this\.panel\.offsetHeight:0,plan:[\w$]+\([\w$]+\),size:[^,]+,body:[^}]+\}"
        self.assertRegex(self.js, shape)

    def test_its_address_keeps_no_typed_value(self):
        # Ids are "*", and of the query only the names (a section's slug whole), without a list's filters.
        self.assertIn('=["_fieldset"]', self.js)
        self.assertIn('=["_changelist_filters"]', self.js)
        self.assertRegex(self.js, r"\.searchParams\.keys\(\)")

    def test_a_form_back_with_its_errors_isnt_its_shape(self):
        self.assertRegex(self.js, r"status===422\|\|[\w$]+\.status===400\)\{[^}]*\.arriving\(!1\)")

    def test_nothing_moves_with_reduced_motion(self):
        from .test_shell_layout import rules  # noqa: PLC0415

        self.assertIn("transition:height .18s", "".join(rules(self.css, ".el-cpanel.el-c-fitting")))
        self.assertRegex(self.css, r"@media \(prefers-reduced-motion:reduce\)\{[^{}]*,\.el-cpanel\.el-c-fitting\{transition:none\}")
        self.assertRegex(self.css, r'html\[data-motion="?reduced"?\] :is\([^)]*\.el-cpanel\.el-c-fitting\)\{transition:none')


class GalleryContainerTests(TestCase):
    """The gallery's sample drawer, dialog and confirmation (ui/gallery.py): fragments that close once saved."""

    def setUp(self):
        self.client.force_login(_user("boss", is_staff=True, is_superuser=True))
        self.url = reverse("admin:ui_gallery")

    def test_the_gallery_opens_them(self):
        body = self.client.get(self.url).content.decode()
        self.assertIn('id="g-containers"', body)
        self.assertIn("data-ui-drawer", body)

    def test_the_sample_drawer_checks_and_closes(self):
        body = self.client.get(self.url + "?part=c-drawer", headers=DRAWER).content.decode()
        self.assertIn("data-ui-title>Add sample</h2>", body)
        self.assertEqual(self.client.post(self.url + "?part=c-drawer", {}, headers=DRAWER).status_code, 422)
        saved = self.client.post(self.url + "?part=c-drawer", {"name": "Ava"}, headers=DRAWER)
        self.assertEqual(saved.status_code, 204)
        confirm = self.client.get(self.url + "?part=c-confirm", headers=DIALOG).content.decode()
        self.assertIn('data-ui-size="sm"', confirm)
        self.assertIn('data-body="plain"', confirm)  # a short confirmation: white, no dividers

    def test_a_dialog_of_fields_has_the_grey_body_and_option_cards(self):
        body = self.client.get(self.url + "?part=c-dialog", headers=DIALOG).content.decode()
        self.assertIn('data-body="sub"', body)
        self.assertIn('<span class="el-choice-aside">€0.00</span>', body)
        self.assertIn('class="el-choice-desc"', body)


class WithoutDrawerFilterTests(SimpleTestCase):
    def test_the_open_drawer_is_dropped_and_the_rest_kept(self):
        from ..templatetags.ui import ui_without_drawer

        self.assertEqual(
            ui_without_drawer("/portal/x/?q=Ava&drawer=%2Fportal%2Fx%2Fadd%2F&p=2"), "/portal/x/?q=Ava&p=2"
        )
        self.assertEqual(ui_without_drawer("/portal/x/"), "/portal/x/")


@override_settings(ROOT_URLCONF=URLS)
class DjangoWidgetsTests(TestCase):
    """Django's two-box selector (filter_horizontal) and calendar (`ui_native_dates = False`) edit in the drawer: their
    scripts come with the frame, and the theme (django_widgets.js) sets them up there and chooses every picked option
    before htmx sends the form."""

    def setUp(self):
        self.client.force_login(_user("boss", is_staff=True, is_superuser=True))
        self.person = _user("jane")
        self.editors = Group.objects.create(name="Editors")
        self.change = reverse("django_widgets_test:auth_user_change", args=[self.person.pk]) + "?_edit=1"

    def test_the_selector_and_the_calendar_open_in_the_drawer(self):
        response = self.client.get(self.change, headers=DRAWER)
        self.assertEqual(response.status_code, 200)
        media = _media(response)
        for script in ("admin/js/SelectFilter2.js", "admin/js/calendar.js", "admin/js/admin/DateTimeShortcuts.js"):
            self.assertLess(media.index(reverse("admin:jsi18n")), media.index(script))
        self.assertContains(response, 'class="selectfilter"')
        self.assertContains(response, "vDateField")
        saved = self.client.post(self.change, {"username": "jane", "groups": [self.editors.pk],
                                               "date_joined_0": "2026-03-01", "date_joined_1": "09:30:00"},
                                 headers=DRAWER)  # fmt: skip
        self.assertEqual(saved.status_code, 204)
        self.assertEqual(list(self.person.groups.all()), [self.editors])

    def test_the_theme_sets_them_up_in_a_container(self):
        from .test_shell_layout import THEME  # noqa: PLC0415

        js = (THEME / "ui.js").read_text(encoding="utf-8")
        self.assertIn('"select.selectfilter, select.selectfilterstacked"', js)  # on formset:added
        self.assertIn(".addCalendar(", js)
        self.assertIn(".addClock(", js)
        self.assertIn(".select_all(", js)  # every chosen option, before htmx reads the form
        self.assertIn('".selectfilter"', js)  # the combo leaves the selector's own select alone


@override_settings(ROOT_URLCONF=URLS)
class WidgetMediaTests(TestCase):
    """A form whose widgets bring scripts and stylesheets opens in its container like any other (its media in the
    frame, loaded by containers.js before it shows), unless the admin keeps editing on pages (`ui_edit_in_page`);
    who may open and save it doesn't change."""

    def setUp(self):
        self.client.force_login(_user("boss", is_staff=True, is_superuser=True))
        self.group = Group.objects.create(name="Editors")
        self.admin = scripted_site._registry[Group]
        self.change = reverse("scripted_test:auth_group_change", args=[self.group.pk])

    def test_the_edit_drawer_brings_the_widgets_media_after_the_javascript_catalog(self):
        response = self.client.get(f"{self.change}?_edit=1", headers=DRAWER)
        self.assertEqual(response.status_code, 200)
        media = _media(response)
        catalog = f'<script src="{reverse("admin:jsi18n")}"></script>'
        self.assertLess(media.index(catalog), media.index('<script src="/static/shop/widget.js"></script>'))
        self.assertIn('<link href="/static/shop/widget.css" media="all" rel="stylesheet">', media)
        self.assertContains(response, 'name="name"')

    def test_it_saves_in_the_container(self):
        response = self.client.post(f"{self.change}?_edit=1", {"name": "Copy desk"}, headers=DRAWER)
        self.assertEqual((response.status_code, json.loads(response["HX-Trigger"])), (204, {"ui:saved": {}}))
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "Copy desk")
        invalid = self.client.post(f"{self.change}?_edit=1", {"name": ""}, headers=DRAWER)
        self.assertEqual(invalid.status_code, 422)
        self.assertIn("shop/widget.js", _media(invalid))  # set up again after the errors come back

    def test_the_header_opens_the_same_form_as_a_page(self):
        url = f"{self.change}?_edit=1"
        body = self.client.get(url, headers=DRAWER).content.decode()
        self.assertIn(f'href="{url}" data-ui-page aria-label="Open as page"', body)
        page = self.client.get(url)
        self.assertContains(page, 'class="el-card el-c-page"')
        self.assertContains(page, '<script src="/static/shop/widget.js"></script>')  # in the page's head
        quick = self.client.get(reverse("scripted_test:auth_group_add") + "?_quick=Ops", headers=DIALOG)
        self.assertNotIn("data-ui-page", quick.content.decode())  # a picker waits for it in the drawer

    def test_a_phone_hides_the_button_not_the_page(self):
        # The header's "Open as page" and the page's card once shared .el-c-page: a phone hid every form page.
        from .test_shell_layout import THEME, rules  # noqa: PLC0415

        body = self.client.get(f"{self.change}?_edit=1", headers=DRAWER).content.decode()
        self.assertIn('el-c-open-page" href=', body)
        css = (THEME / "ui.css").read_text(encoding="utf-8")
        self.assertIn("display:none", rules(css, ".el-c-open-page"))
        self.assertNotIn("display:none", "".join(rules(css, ".el-c-page")))

    def test_a_form_without_widget_media_brings_none(self):
        response = self.client.get(_url("group", "change", Group.objects.create(name="Plain").pk) + "?_fieldset=group",
                                   headers=DIALOG)  # fmt: skip
        self.assertNotIn("data-ui-media", response.content.decode())

    def test_one_field_dialog_brings_its_widgets_media(self):
        url = reverse("scripted_test:auth_group_field", args=[self.group.pk, "name"])
        response = self.client.get(url, headers=DIALOG)
        self.assertEqual(response.status_code, 200)
        self.assertIn("shop/widget.js", _media(response))
        self.assertContains(self.client.get(url), '<script src="/static/shop/widget.js"></script>')  # as a page

    def test_an_admin_can_keep_editing_on_pages(self):
        field = reverse("scripted_test:auth_group_field", args=[self.group.pk, "name"])
        with mock.patch.object(type(self.admin), "ui_edit_in_page", True):
            for url, kind in ((f"{self.change}?_edit=1", DRAWER), (field, DIALOG)):
                with self.subTest(url):
                    response = self.client.get(url, headers=kind)
                    self.assertEqual((response.status_code, response["HX-Redirect"]), (204, url))
                    self.assertEqual(self.client.get(url).status_code, 200)  # the page
            add = reverse("scripted_test:auth_group_add")
            self.assertEqual(self.client.get(add, headers=DRAWER).status_code, 200)  # adding: ui_add_container
            saved = self.client.post(f"{self.change}?_edit=1", {"name": "Desk"})
            self.assertRedirects(saved, self.change, fetch_redirect_response=False)

    def test_who_may_open_and_save_it_is_unchanged(self):
        self.client.force_login(_user("viewer", is_staff=True))
        self.assertEqual(self.client.get(f"{self.change}?_edit=1", headers=DRAWER).status_code, 403)
        self.assertEqual(self.client.post(f"{self.change}?_edit=1", {"name": "X"}, headers=DRAWER).status_code, 403)
        field = reverse("scripted_test:auth_group_field", args=[self.group.pk, "name"])
        self.assertEqual(self.client.get(field, headers=DIALOG).status_code, 404)
        self.assertEqual(self.client.get(reverse("scripted_test:auth_group_add"), headers=DRAWER).status_code, 403)
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "Editors")

    def test_the_widget_media_of_a_form_and_its_formsets(self):
        from django import forms

        from .urls_containers import ScriptedWidget

        class Row(forms.Form):
            note = forms.CharField(widget=ScriptedWidget)

        rows = forms.formset_factory(Row)()
        self.assertIsNone(containers.widget_media(forms.Form()))
        media = containers.widget_media(forms.Form(), [rows])
        self.assertEqual(media._js, [reverse("admin:jsi18n"), "shop/widget.js"])
        self.assertEqual(media._css, {"all": ["shop/widget.css"]})
        self.assertIsNone(containers.widget_media(None))
