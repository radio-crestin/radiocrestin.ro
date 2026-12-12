"""The document editor and the status wizards (ui/editor.py, ui/wizard.py): the editor's pages, autosave and its
answers, the preview, the review dialog, duplicate, the wizard's steps in the drawer and as a page, and who may use
them."""

import json
from contextlib import contextmanager
from unittest import mock

from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase, override_settings
from django.urls import reverse

from ..package import here

URLS = here(".tests.urls_editor")
EDITOR = {"X-UI-Editor": "1", "HX-Request": "true"}
DRAWER = {"HX-Request": "true", "X-UI-Container": "drawer"}
DIALOG = {"HX-Request": "true", "X-UI-Container": "dialog"}


def _user(name, *perms, **flags):
    user = get_user_model().objects.create(username=name, email=f"{name}@example.com", is_active=True, is_staff=True,
                                           **flags)  # fmt: skip
    user.user_permissions.set(Permission.objects.filter(codename__in=perms))
    return user


def _url(view, *args, site="editor_test"):
    return reverse(f"{site}:auth_group_{view}", args=args)


@override_settings(ROOT_URLCONF=URLS)
class EditorPageTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))

    def test_the_add_page_is_the_editor(self):
        response = self.client.get(_url("add"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "ui/editor/editor.html")
        body = response.content.decode()
        self.assertIn('data-ed-title>Create group</', body)
        self.assertIn('data-autosave="1"', body)
        self.assertIn("Review group", body)  # the primary
        self.assertIn('data-preview-url="/editor-test/auth/group/preview/"', body)  # the preview, drawn from the form
        self.assertNotIn("data-dirty-guard", body)  # autosave: nothing to lose
        self.assertIn('data-ed-after-key inert', body)  # what waits for the name

    def test_without_autosave_leaving_asks(self):
        response = self.client.get(_url("add", site="guarded_test"))
        self.assertContains(response, "data-dirty-guard")
        self.assertContains(response, "leave-guard")

    def test_the_editor_of_a_record_and_its_record_page(self):
        group = Group.objects.create(name="Editors")
        response = self.client.get(_url("editor", group.pk))
        self.assertTemplateUsed(response, "ui/editor/editor.html")
        self.assertContains(response, 'href="%s" data-ed-close' % _url("change", group.pk))
        record = self.client.get(_url("change", group.pk))
        self.assertTemplateNotUsed(record, "ui/editor/editor.html")  # the change URL stays the record's page

    def test_permissions(self):
        group = Group.objects.create(name="Editors")
        self.client.force_login(_user("viewer", "view_group"))
        self.assertEqual(self.client.get(_url("add")).status_code, 403)
        self.assertEqual(self.client.get(_url("editor", group.pk)).status_code, 403)
        self.assertEqual(self.client.post(_url("duplicate", group.pk)).status_code, 403)
        self.assertEqual(self.client.get(_url("review", group.pk)).status_code, 403)
        self.assertEqual(self.client.get(_url("preview", group.pk, "doc")).status_code, 200)  # viewing is enough
        self.assertEqual(self.client.post(_url("preview_add", "doc")).status_code, 403)

    def test_a_hidden_record_answers_as_a_missing_one(self):
        # Permission first (of no record: may they change, or view, any?): a record the person may not use answers
        # 403 as a missing one does, never "doesn't exist" for one and 403 for the other.
        group = Group.objects.create(name="Editors")
        missing = group.pk + 1000
        asks = {
            ("view_group",): [("get", "editor"), ("get", "review"), ("get", "wizard", "rename")],
            (): [("post", "duplicate"), ("get", "history")],
        }
        from .urls_editor import editor_site  # noqa: PLC0415

        unread = mock.patch.object(type(editor_site._registry[Group]), "get_ui_timeline", side_effect=AssertionError)
        for perms, views in asks.items():
            self.client.force_login(_user(f"staff-{len(perms)}", *perms))
            for method, view, *more in views:
                for pk in (group.pk, missing):
                    with self.subTest(view=view, pk=pk), unread:  # nothing of the record read before the answer
                        response = getattr(self.client, method)(_url(view, pk, *more))
                        self.assertEqual(response.status_code, 403)
        self.client.force_login(_user("chief", is_superuser=True))
        self.assertEqual(self.client.get(_url("editor", missing)).status_code, 302)  # Django's "doesn't exist"


@override_settings(ROOT_URLCONF=URLS)
class EditLinkTests(TestCase):
    """Every link that asks for the record's whole form ("Edit <name>", `?_edit=1`) opens the editor instead."""

    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))

    def test_edit_goes_to_the_editor(self):
        group = Group.objects.create(name="Draft")
        url = _url("change", group.pk) + "?_edit=1"
        drawer = self.client.get(url, headers=DRAWER)
        self.assertEqual((drawer.status_code, drawer["HX-Redirect"]), (204, _url("editor", group.pk)))
        self.assertRedirects(self.client.get(url), _url("editor", group.pk), fetch_redirect_response=False)
        section = self.client.get(_url("change", group.pk) + "?_fieldset=name", headers=DRAWER)
        self.assertEqual(section["HX-Redirect"], _url("editor", group.pk))

    def test_a_record_the_editor_refuses_keeps_the_drawer_form(self):
        group = Group.objects.create(name="final group")
        response = self.client.get(_url("change", group.pk) + "?_edit=1", headers=DRAWER)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-ui-frame")

    def test_the_record_actions(self):
        from ..ui.record_actions import object_actions
        from .urls_editor import editor_site

        group = Group.objects.create(name="Draft")
        request = self.client.get(_url("change", group.pk)).wsgi_request
        found = {str(action.label): action for action in object_actions(editor_site._registry[Group], request, group)}
        self.assertEqual((found["Edit group"].url, found["Edit group"].container), (_url("editor", group.pk), "page"))
        self.assertEqual(found["Duplicate group"].attrs["data-ui-pending"], "Duplicating…")
        final = Group.objects.create(name="final group")
        found = {str(action.label): action for action in object_actions(editor_site._registry[Group], request, final)}
        self.assertEqual(found["Edit group"].container, "drawer")  # the editor refuses it: the drawer's form


@override_settings(ROOT_URLCONF=URLS)
class AutosaveTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))

    def test_the_key_field_creates_a_draft_then_each_change_saves_it(self):
        response = self.client.post(_url("add"), {"name": "Drafts", "_ui_editor": "autosave"}, headers=EDITOR)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        group = Group.objects.get(name="Drafts")
        self.assertTrue(data["ok"])
        self.assertEqual(data["url"], _url("editor", group.pk))
        self.assertEqual(data["record"], _url("change", group.pk))
        self.assertTrue(data["status"].startswith("Draft saved at "))
        self.assertEqual(data["review"], "")
        self.assertEqual(LogEntry.objects.get(object_id=str(group.pk)).action_flag, ADDITION)

        again = self.client.post(_url("editor", group.pk), {"name": "Drafts 2", "_ui_editor": "autosave"},
                                 headers=EDITOR)  # fmt: skip
        self.assertTrue(again.json()["ok"])
        group.refresh_from_db()
        self.assertEqual(group.name, "Drafts 2")
        self.assertTrue(LogEntry.objects.filter(object_id=str(group.pk), action_flag=CHANGE).exists())

    def test_an_invalid_form_comes_back_with_its_errors(self):
        response = self.client.post(_url("add"), {"name": "", "_ui_editor": "autosave"}, headers=EDITOR)
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertFalse(data["ok"])
        self.assertIn('aria-invalid="true"', data["form"])
        self.assertFalse(Group.objects.exists())

    def test_review_saves_then_says_where_the_review_is(self):
        response = self.client.post(_url("add"), {"name": "Ready", "_ui_editor": "review"}, headers=EDITOR)
        group = Group.objects.get(name="Ready")
        data = response.json()
        self.assertEqual(data["review"], _url("review", group.pk))
        self.assertEqual(data["url"], _url("editor", group.pk))  # cancelling the review keeps editing this one

    def test_without_the_script_a_save_goes_on_to_the_review(self):
        response = self.client.post(_url("add"), {"name": "Plain", "_ui_editor": "review"})
        group = Group.objects.get(name="Plain")
        self.assertRedirects(response, _url("review", group.pk), fetch_redirect_response=False)


@override_settings(ROOT_URLCONF=URLS)
class PreviewTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))

    def test_the_preview_draws_what_the_form_holds_without_saving(self):
        group = Group.objects.create(name="Saved")
        response = self.client.post(_url("preview", group.pk, "doc"), {"name": "Unsaved"})
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "ui/editor/document.html")
        self.assertEqual(response.context["obj"].name, "Unsaved")
        group.refresh_from_db()
        self.assertEqual(group.name, "Saved")

    def test_an_unknown_tab(self):
        group = Group.objects.create(name="Saved")
        self.assertEqual(self.client.get(_url("preview", group.pk, "pdf")).status_code, 404)


@override_settings(ROOT_URLCONF=URLS)
class ReviewTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))
        self.group = Group.objects.create(name="Draft")

    def test_the_dialog(self):
        response = self.client.get(_url("review", self.group.pk), headers=DIALOG)
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertTrue(body.lstrip().startswith('<div class="el-c el-review" data-ui-frame data-ui-size="lg"'))
        self.assertIn('value="plain" checked data-primary="Save"', body)  # the first choice by default
        self.assertIn('data-primary="Save loud"', body)
        self.assertIn('hx-post="%s"' % _url("review", self.group.pk), body)

    def test_the_choice_then_the_record_page(self):
        response = self.client.post(_url("review", self.group.pk), {"mode": "loud"}, headers=DIALOG)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response["HX-Redirect"], _url("change", self.group.pk))
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "Draft (reviewed, loud)")

    def test_what_went_wrong_shows_in_the_dialog(self):
        self.group.name = "fail"
        self.group.save()
        response = self.client.post(_url("review", self.group.pk), {"mode": "plain"}, headers=DIALOG)
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, "This group can&#x27;t be reviewed.", status_code=422)

    def test_the_address_can_pick_the_choice(self):
        response = self.client.get(_url("review", self.group.pk) + "?mode=loud", headers=DIALOG)
        self.assertContains(response, 'value="loud" checked')
        self.assertContains(response, "<span>Save loud</span>")  # the primary follows

    def test_an_unknown_choice(self):
        response = self.client.post(_url("review", self.group.pk), {"mode": "shout"}, headers=DIALOG)
        self.assertEqual(response.status_code, 422)
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "Draft")

    def test_opened_directly_it_is_a_page(self):
        response = self.client.get(_url("review", self.group.pk))
        self.assertTemplateUsed(response, "ui/editor/review.html")


@override_settings(ROOT_URLCONF=URLS)
class DuplicateTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))
        self.group = Group.objects.create(name="Original")

    def test_only_a_post(self):
        self.assertEqual(self.client.get(_url("duplicate", self.group.pk)).status_code, 405)

    def test_the_copy_opens_in_the_editor(self):
        response = self.client.post(_url("duplicate", self.group.pk), headers={"HX-Request": "true"})
        copy = Group.objects.get(name="Original (copy 2)")
        self.assertEqual((response.status_code, response["HX-Redirect"]), (204, _url("editor", copy.pk)))
        self.assertEqual(LogEntry.objects.get(object_id=str(copy.pk)).action_flag, ADDITION)
        page = self.client.post(_url("duplicate", self.group.pk))
        self.assertEqual(page.status_code, 302)


@override_settings(ROOT_URLCONF=URLS)
class WizardTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))
        self.group = Group.objects.create(name="Old")
        self.url = _url("wizard", self.group.pk, "rename")

    def test_the_first_step_in_the_drawer(self):
        response = self.client.get(self.url, headers=DRAWER)
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('data-ui-frame data-ui-size="sm"', body)
        self.assertIn('<p class="el-c-eyebrow">Rename group · Step 1 of 2</p>', body)
        self.assertIn("data-ui-cancel", body)  # Cancel on the first step
        self.assertIn('name="_wizard_go" value="next"', body)

    def test_a_step_with_errors_comes_back_with_them(self):
        response = self.client.post(self.url, {"_wizard_step": "name", "_wizard_go": "next"}, headers=DRAWER)
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, 'aria-invalid="true"', status_code=422)
        self.assertContains(response, "This field is required.", status_code=422)

    def test_next_then_back_then_confirm(self):
        step2 = self.client.post(self.url, {"_wizard_step": "name", "_wizard_go": "next", "name-name": "New"},
                                 headers=DRAWER)  # fmt: skip
        body = step2.content.decode()
        self.assertIn('data-ui-size="md"', body)  # the summary column widens the drawer
        self.assertIn("Step 2 of 2", body)
        self.assertIn('<input type="hidden" name="name-name" value="New">', body)  # the earlier answer travels
        self.assertIn("<dd>New</dd>", body)
        self.assertIn('value="back"', body)

        back = self.client.post(self.url, {"_wizard_step": "confirm", "_wizard_go": "back", "name-name": "New"},
                                headers=DRAWER)  # fmt: skip
        self.assertContains(back, "Step 1 of 2")
        self.assertContains(back, 'value="New"')  # what was chosen

        done = self.client.post(self.url, {"_wizard_step": "confirm", "_wizard_go": "confirm", "name-name": "New",
                                           "confirm-note": ""}, headers=DRAWER)  # fmt: skip
        self.assertEqual(done.status_code, 204)
        self.assertEqual(json.loads(done["HX-Trigger"]), {"ui:saved": {}})
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "New")

    def test_steps_answered_in_advance(self):
        response = self.client.get(f"{self.url}?name-name=Ahead", headers=DRAWER)
        self.assertContains(response, "Step 2 of 2")

    def test_a_failure_in_done_shows_above_the_form(self):
        response = self.client.post(self.url, {"_wizard_step": "confirm", "_wizard_go": "confirm",
                                               "name-name": "taken"}, headers=DRAWER)  # fmt: skip
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, "That name is taken.", status_code=422)
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "Old")

    def test_as_a_page_confirm_goes_back_to_the_record(self):
        self.assertTemplateUsed(self.client.get(self.url), "ui/wizard/page.html")
        response = self.client.post(self.url, {"_wizard_step": "confirm", "_wizard_go": "confirm", "name-name": "New"})
        self.assertRedirects(response, _url("change", self.group.pk), fetch_redirect_response=False)

    def test_a_disabled_wizard_says_why_and_offers_no_step(self):
        self.group.name = "locked group"
        self.group.save()
        response = self.client.get(self.url, headers=DRAWER)
        self.assertContains(response, "Locked groups keep their name.")
        self.assertNotContains(response, 'value="next"')
        posted = self.client.post(self.url, {"_wizard_step": "confirm", "_wizard_go": "confirm", "name-name": "X"},
                                  headers=DRAWER)  # fmt: skip
        self.assertNotEqual(posted.status_code, 204)
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "locked group")

    def test_only_who_may_change_the_record(self):
        self.client.force_login(_user("viewer", "view_group"))
        self.assertEqual(self.client.get(self.url, headers=DRAWER).status_code, 403)
        self.assertEqual(self.client.get(_url("wizard", self.group.pk, "nope")).status_code, 404)


@contextmanager
def first_read_is(stale):
    """The admin's first read of the record gives `stale` (what the page showed); the reads after it, the database:
    the record changed between the page and its save."""
    from .urls_editor import EditorGroupAdmin

    real = EditorGroupAdmin.get_object
    reads = []

    def get_object(admin, request, object_id, from_field=None):
        reads.append(object_id)
        return stale if len(reads) == 1 else real(admin, request, object_id, from_field)

    with mock.patch.object(EditorGroupAdmin, "get_object", get_object):
        yield reads


@override_settings(ROOT_URLCONF=URLS)
class LockedRecordDecidesTests(TestCase):
    """Each save of the editor, the review and the wizard reads the record again, locked, inside its transaction,
    and asks again: what the first read allowed doesn't decide the write (a draft finalised meanwhile)."""

    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))
        self.group = Group.objects.create(name="Draft")
        self.stale = Group.objects.get(pk=self.group.pk)
        self.group.name = "final group"  # someone else finalised it after the page was loaded
        self.group.save()

    def test_the_editor_s_save(self):
        with first_read_is(self.stale) as reads:
            answer = self.client.post(_url("editor", self.group.pk), {"name": "Changed", "_ui_editor": "autosave"},
                                      headers=EDITOR)  # fmt: skip
        self.assertGreaterEqual(len(reads), 2)
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(answer.json(), {"ok": False, "error": "A final group stays as it is."})
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "final group")

    def test_the_review(self):
        with first_read_is(self.stale):
            answer = self.client.post(_url("review", self.group.pk), {"mode": "plain"}, headers=DIALOG)
        self.assertEqual(answer.status_code, 422)
        self.assertContains(answer, "This group changed meanwhile and can&#x27;t be reviewed now.", status_code=422)
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "final group")  # review_document didn't run

    def test_the_wizard_s_confirm(self):
        self.group.name = "locked group"
        self.group.save()
        with first_read_is(self.stale):
            answer = self.client.post(_url("wizard", self.group.pk, "rename"), {
                "_wizard_step": "confirm", "_wizard_go": "confirm", "name-name": "New",
            }, headers=DRAWER)  # fmt: skip
        self.assertEqual(answer.status_code, 422)
        self.assertContains(answer, "Locked groups keep their name.", status_code=422)
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "locked group")

    def test_permission_is_asked_again_on_the_locked_record(self):
        from .urls_editor import EditorGroupAdmin

        allowed = iter([True, False])  # the first read may, the locked record may not (an object permission)
        with mock.patch.object(EditorGroupAdmin, "has_change_permission", lambda *args, **kwargs: next(allowed, False)):
            self.group.name = "Old"
            self.group.save()
            answer = self.client.post(_url("wizard", self.group.pk, "rename"), {
                "_wizard_step": "confirm", "_wizard_go": "confirm", "name-name": "New",
            }, headers=DRAWER)  # fmt: skip
        self.assertEqual(answer.status_code, 403)
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "Old")
