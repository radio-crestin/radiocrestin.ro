"""The record page (themes/dashboard/DESIGN_SYSTEM.md §8 Detail; ui/record.py, ui/record_actions.py, ui/timeline.py):
its actions (the default list, permissions, the header's split, the row menu), and the page that renders them."""

import datetime as dt
import re
import json
from pathlib import Path
from unittest import mock

from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.template import Context, Template
from django.db import connection
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.template.loader import render_to_string
from django.utils import translation
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from ..audit import record

from ..package import here
from ..ui.models import ColumnChoice
from ..ui.pages import Action, DetailRow, NextStep
from ..ui.notes import Note, render_note
from ..ui.record import EMPTY, BreakdownRow, _blank, _or_empty, time_html
from ..ui.record_actions import ObjectAction, header_actions, object_actions, row_menu
from ..ui.timeline import timeline
from .urls_record import USERNAME, actions_site, related_site, state_site

URLS = here(".tests.urls_record")


def _user(name, *perms, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    user = user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, "is_staff": True, **flags})
    for codename in perms:
        user.user_permissions.add(Permission.objects.get(codename=codename))
    return user_model.objects.get(pk=user.pk)  # permissions read afresh


def _request(user, path="/"):
    request = RequestFactory().get(path)
    request.user = user
    return request


class BlankValueTests(SimpleTestCase):
    """A read-only value or a related cell shows "—" only when it shows nothing: a picture or a player alone shows."""

    def test_a_preview_alone_is_not_blank(self):
        previews = ('<img src="/cover.jpg" alt="">', '<video src="/clip.mp4" controls></video>',
                    '<audio src="/sound.mp3" controls></audio>', '<p><video src="/v.mp4"></video></p>')  # fmt: skip
        for preview in previews:
            with self.subTest(preview=preview):
                self.assertFalse(_blank(preview))
                self.assertEqual(_or_empty(preview), preview)

    def test_no_text_and_no_preview_is_blank(self):
        for value in ("", "-", "  ", "<span> </span>", '<a href="/x/"></a>'):
            with self.subTest(value=value):
                self.assertTrue(_blank(value))
                self.assertEqual(_or_empty(value), EMPTY)
        self.assertFalse(_blank("<b>Monday</b>"))


class NextStepProgressTests(SimpleTestCase):
    """One step of several says how far along: its words, and a bar that is a progressbar with values."""

    def render(self, **progress):
        return render_to_string("ui/components/next_step.html", {"step": NextStep("Check this station", **progress)})

    def test_a_bar_with_a_percent_is_a_progressbar_named_by_the_step(self):
        with translation.override("ro"):  # a decimal comma would break aria-valuenow
            html = self.render(progress="2 of 3 stations checked", percent=200 / 3)
        bar = re.search(r'<span class="el-next-progress" ([^>]*)>', html).group(1)
        self.assertIn('role="progressbar"', bar)
        self.assertIn('aria-label="Check this station"', bar)
        self.assertIn('aria-valuemin="0" aria-valuemax="100" aria-valuenow="67"', bar)
        self.assertIn('aria-valuetext="2 of 3 stations checked"', bar)
        self.assertIn('<svg class="el-next-bar"', html)
        self.assertIn("<span>2 of 3 stations checked</span>", html)

    def test_words_alone_without_a_percent_and_nothing_without_progress(self):
        html = self.render(progress="Almost there")
        self.assertIn('<span class="el-next-progress">Almost there</span>', html)
        self.assertNotIn("progressbar", html)
        self.assertNotIn("el-next-bar", html)
        self.assertNotIn("el-next-progress", self.render(text="Nothing to count"))


@override_settings(ROOT_URLCONF=URLS)
class NextStepFirstTests(TestCase):
    """A record's next step opens the main column; `ui_next_step_first` puts it right under the header instead,
    across the page, before the key facts, once."""

    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))
        group = Group.objects.create(name="Editors")
        self.url = reverse("record_actions_test:auth_group_change", args=[group.pk])
        step = NextStep("Review this group", action=Action("Review", href="#review"), progress="1 of 2", percent=50)
        self.admin = type(actions_site._registry[Group])
        patcher = mock.patch.object(self.admin, "get_ui_next_step", lambda *args: step)
        patcher.start()
        self.addCleanup(patcher.stop)

    def detail(self):
        html = self.client.get(self.url).content.decode()
        return html[html.index('id="ui-detail"') :]

    def test_the_step_opens_the_main_column_by_default(self):
        detail = self.detail()
        self.assertNotIn("el-next-first", detail)
        self.assertEqual(detail.count("el-next-step"), 1)
        self.assertLess(detail.index("el-record-main"), detail.index("el-next-step"))

    def test_first_puts_it_under_the_header_before_the_columns(self):
        with mock.patch.object(self.admin, "ui_next_step_first", True):
            detail = self.detail()
        self.assertEqual(detail.count("el-next-step"), 1)
        self.assertLess(detail.index('class="el-next-first"'), detail.index("el-next-step"))
        self.assertLess(detail.index("el-next-step"), detail.index("el-record-cols"))
        self.assertIn('role="progressbar"', detail)


class ObjectActionTests(SimpleTestCase):
    def test_kind_and_container_are_checked(self):
        with self.assertRaises(ValueError):
            ObjectAction("Send", "/send/", kind="loud")
        with self.assertRaises(ValueError):
            ObjectAction("Send", "/send/", container="popup")

    def test_its_container_is_in_its_attributes(self):
        self.assertIn("data-ui-drawer", ObjectAction("Edit", "/e/", container="drawer").link_attrs)
        dialog = ObjectAction("Delete", "/d/", container="dialog", size="sm", shortcut="D").link_attrs
        self.assertEqual((dialog["data-ui-dialog"], dialog["data-ui-size"]), ("", "sm"))
        self.assertEqual((dialog["data-ui-shortcut"], dialog["aria-keyshortcuts"]), ("d", "D"))
        self.assertNotIn("data-ui-dialog", ObjectAction("Open", "/o/").link_attrs)

    def test_the_header_shows_three_buttons_primary_first_and_the_rest_in_the_menu(self):
        actions = [
            ObjectAction("One", "/1/"),
            ObjectAction("Two", "/2/"),
            ObjectAction("Main", "/m/", kind="primary"),
            ObjectAction("Three", "/3/"),
            ObjectAction("Delete", "/d/", kind="danger"),
            ObjectAction("Open", "/o/", group="Change status"),
            ObjectAction("History", "/h/", group="Actions"),
            ObjectAction("Close", "/c/", group="Change status"),
        ]
        header = header_actions(actions)
        self.assertEqual([a.label for a in header.buttons], ["Main", "One", "Two"])
        menu = [(s.heading, [a.label for a in s.actions]) for s in header.menu]
        self.assertEqual(
            menu,
            [(None, ["Three"]), ("Change status", ["Open", "Close"]), ("Actions", ["History"]), (None, ["Delete"])],
        )

    def test_no_actions_no_header(self):
        self.assertFalse(header_actions([]))


@override_settings(ROOT_URLCONF=URLS)
class DefaultActionsTests(TestCase):
    def setUp(self):
        self.group = Group.objects.create(name="Editors")
        self.admin = actions_site._registry[Group]

    def _labels(self, user):
        return [(a.label, a.kind, a.container, a.group) for a in object_actions(self.admin, _request(user), self.group)]

    def test_the_admins_actions_then_edit_history_and_delete(self):
        boss = _user("boss", is_superuser=True)
        change = reverse("record_actions_test:auth_group_change", args=[self.group.pk])
        self.assertEqual(
            self._labels(boss),
            [
                ("Send group", "secondary", "post", None),
                ("Approve group", "primary", "post", None),
                ("Rename group", "secondary", "dialog", None),
                ("Wipe group", "danger", "post", None),
                ("Open group", "secondary", "post", "Change status"),
                ("Close group", "secondary", "post", "Change status"),
                ("Edit group", "secondary", "drawer", None),
                ("View history", "secondary", "page", "Actions"),
                ("Delete group", "danger", "dialog", None),
            ],
        )
        edit = next(a for a in object_actions(self.admin, _request(boss), self.group) if a.label == "Edit group")
        self.assertEqual((edit.url, edit.shortcut), (f"{change}?_edit=1", "E"))

    def test_only_what_the_person_may_do(self):
        viewer = _user("viewer", "view_group")
        self.assertEqual(
            [label for label, *_ in self._labels(viewer)],
            ["Send group", "Rename group", "Open group", "Close group", "View history"],
        )

    def test_the_row_menu_opens_the_record_first_and_copies_its_id_before_the_destructive_ones(self):
        sections = row_menu(self.admin, _request(_user("boss", is_superuser=True)), self.group)
        labels = [[a.label for a in s.actions] for s in sections]
        self.assertEqual(labels[0][:3], ["Open", "Send group", "Approve group"])
        self.assertEqual(labels[-2:], [["Copy ID"], ["Wipe group", "Delete group"]])

    def test_an_override_follows_the_records_state(self):
        boss = _user("boss", is_superuser=True)
        admin = state_site._registry[Group]
        draft = Group.objects.create(name="Draft notes")
        first = object_actions(admin, _request(boss), draft)[0]
        self.assertEqual((first.label, first.kind, first.container), ("Publish group", "primary", "post"))
        published = object_actions(admin, _request(boss), self.group)[0]
        self.assertEqual((published.label, published.disabled), ("Unpublish group", True))


@override_settings(ROOT_URLCONF=URLS)
class HeaderRenderTests(TestCase):
    def setUp(self):
        self.boss = _user("boss", is_superuser=True)
        self.client.force_login(self.boss)

    def test_buttons_menu_and_a_post_with_its_token(self):
        group = Group.objects.create(name="Editors")
        response = self.client.get(reverse("record_actions_test:auth_group_change", args=[group.pk]))
        head = response.content.decode().split('id="ui-detail-head"')[1].split("</header>")[0]
        self.assertIn("Approve group", head.split('aria-label="More actions"')[0])  # a header button
        self.assertIn('name="csrfmiddlewaretoken"', head)
        self.assertIn("data-ui-dialog", head)
        self.assertIn('class="el-pop-opt danger"', head)  # Wipe, Delete: red, in the menu

    def test_a_disabled_action_says_why(self):
        group = Group.objects.create(name="Published")
        response = self.client.get(reverse("record_state_test:auth_group_change", args=[group.pk]))
        self.assertContains(response, 'aria-disabled="true" data-tip="Published groups stay published."')

    def test_the_row_menu_tag(self):
        group = Group.objects.create(name="Editors")
        request = _request(self.boss)
        request.resolver_match = type("Match", (), {"namespace": "record_actions_test"})()
        html = Template("{% load ui_record %}{% object_actions_menu group %}").render(
            Context({"group": group, "request": request})
        )
        self.assertIn('aria-label="Actions for Editors"', html)
        self.assertIn(reverse("record_actions_test:auth_group_change", args=[group.pk]), html)
        self.assertEqual(Template("{% load ui_record %}{% object_actions_menu thing %}").render(
            Context({"thing": object(), "request": request})), "")  # fmt: skip


META_FORM = {"meta-TOTAL_FORMS": "2", "meta-INITIAL_FORMS": "1", "meta-MIN_NUM_FORMS": "0", "meta-MAX_NUM_FORMS": "50"}


def _saved_toasts(client, page):
    """The "Changes saved" toasts the record page's #ui-detail brings out of band when it loads again (ui:saved)."""
    region = client.get(page, headers={"HX-Request": "true", "HX-Target": "ui-detail"}).content.decode()
    toasts = region.partition('<div id="ui-toasts" hx-swap-oob="beforeend">')[2]
    return toasts.count('data-ui-toast role="status">') if "Changes saved" in toasts else 0


@override_settings(ROOT_URLCONF=URLS)
class MetadataTests(TestCase):
    """The metadata dialog: only for the admin's `ui_metadata_field`, only when the page shows it and it isn't
    read-only, saved through the admin's own form, save_model and log_change."""

    def setUp(self):
        self.boss = _user("boss", is_superuser=True)
        self.client.force_login(self.boss)
        self.choice = ColumnChoice.objects.create(user=self.boss, page="shop.order", hidden={"segment": "vip"})

    def _url(self, site, name="change"):
        return reverse(f"{site}:admin_portal_columnchoice_{name}", args=[self.choice.pk])

    def test_the_dialog_saves_through_the_admin(self):
        page = self.client.get(self._url("record_meta_test"))
        self.assertContains(page, 'id="ui-metadata"')
        self.assertContains(page, self._url("record_meta_test", "metadata"))
        self.assertContains(page, "segment")
        data = {**META_FORM, "meta-0-key": "segment", "meta-0-value": "enterprise", "meta-1-key": "crm",
                "meta-1-value": "hs_1"}  # fmt: skip
        response = self.client.post(self._url("record_meta_test", "metadata"), data, headers={"HX-Request": "true"})
        self.assertEqual((response.status_code, json.loads(response["HX-Trigger"])), (204, {"ui:saved": {}}))
        self.choice.refresh_from_db()
        self.assertEqual(self.choice.hidden, {"segment": "enterprise", "crm": "hs_1"})
        self.assertTrue(LogEntry.objects.filter(object_id=str(self.choice.pk), action_flag=CHANGE).exists())
        self.assertEqual(_saved_toasts(self.client, self._url("record_meta_test")), 1)  # as a section's save

    def test_a_key_is_used_once(self):
        data = {**META_FORM, "meta-0-key": "a", "meta-0-value": "1", "meta-1-key": "a", "meta-1-value": "2"}
        response = self.client.post(self._url("record_meta_test", "metadata"), data)
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, "Each key can be used once.", status_code=422)
        self.choice.refresh_from_db()
        self.assertEqual(self.choice.hidden, {"segment": "vip"})

    def test_a_field_the_page_doesnt_show_has_no_module_and_no_dialog(self):
        page = self.client.get(self._url("record_hidden_meta_test"))
        self.assertNotContains(page, 'id="ui-metadata"')
        self.assertEqual(self.client.get(self._url("record_hidden_meta_test", "metadata")).status_code, 404)
        posted = self.client.post(self._url("record_hidden_meta_test", "metadata"), {**META_FORM, "meta-0-key": "x"})
        self.assertEqual(posted.status_code, 403)
        self.choice.refresh_from_db()
        self.assertEqual(self.choice.hidden, {"segment": "vip"})

    def test_a_read_only_field_shows_without_its_pencil_and_has_no_dialog(self):
        page = self.client.get(self._url("record_readonly_meta_test"))
        self.assertContains(page, 'id="ui-metadata"')
        self.assertNotContains(page, self._url("record_readonly_meta_test", "metadata"))
        self.assertEqual(self.client.get(self._url("record_readonly_meta_test", "metadata")).status_code, 404)
        posted = self.client.post(self._url("record_readonly_meta_test", "metadata"), {**META_FORM, "meta-0-key": "x"})
        self.assertEqual(posted.status_code, 403)

    def test_the_locked_record_is_checked_again_before_the_save(self):
        data = {**META_FORM, "meta-0-key": "segment", "meta-0-value": "enterprise"}
        with mock.patch(here(".ui.record.metadata_editable"), side_effect=[True, False]):
            response = self.client.post(self._url("record_meta_test", "metadata"), data)
        self.assertEqual(response.status_code, 403)  # it became read-only between the first read and the lock
        self.choice.refresh_from_db()
        self.assertEqual(self.choice.hidden, {"segment": "vip"})

    def test_someone_who_may_only_view_gets_no_dialog(self):
        viewer = _user("viewer", "view_columnchoice")
        self.client.force_login(viewer)
        page = self.client.get(self._url("record_meta_test"))
        self.assertContains(page, 'id="ui-metadata"')
        self.assertNotContains(page, self._url("record_meta_test", "metadata"))
        self.assertEqual(self.client.post(self._url("record_meta_test", "metadata"), META_FORM).status_code, 403)


@override_settings(ROOT_URLCONF=URLS)
class RelatedTableTests(TestCase):
    """Related records come from the related admin's own queryset and object permissions, never the relation's."""

    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))
        self.group = Group.objects.create(name="Editors")
        for name in ("alice", "bob", "secret-sam", "private-pat"):
            self.group.user_set.add(_user(name))

    def _module(self, key="related-1"):
        response = self.client.get(reverse("record_related_test:auth_group_change", args=[self.group.pk]))
        return response, next(m for m in response.context["ui_table_modules"] if m.key == key)

    def test_rows_and_count_follow_the_related_admins_queryset_and_permissions(self):
        response, module = self._module()
        shown = sorted(str(getattr(row.obj, USERNAME)) for row in module.rows)
        self.assertEqual([name.split("@")[0] for name in shown], ["alice", "bob"])
        self.assertEqual(module.count, 3)  # its queryset: no "secret-sam"; "private-pat" counted, not shown
        table = response.content.decode().split('id="ui-related-1"')[1].split("</section>")[0]
        self.assertNotIn("secret-sam", table)
        self.assertNotIn("private-pat", table)

    def test_more_and_add_links_name_this_record(self):
        _response, module = self._module()
        users = reverse("record_related_test:auth_user_changelist")
        self.assertEqual(module.more, f"{users}?groups__id__exact={self.group.pk}")
        self.assertEqual(module.add, f"{reverse('record_related_test:auth_user_add')}?groups={self.group.pk}")

    def test_an_inline_is_a_table_only_for_whoever_may_view_it(self):
        _response, module = self._module("inline-1")
        self.assertEqual(module.count, 4)
        response = self.client.get(reverse("record_hidden_inline_test:auth_group_change", args=[self.group.pk]))
        self.assertEqual(response.context["ui_table_modules"], [])

    def test_a_related_list_the_person_may_not_view_isnt_shown(self):
        viewer = _user("viewer", "view_group", "change_group")
        self.client.force_login(viewer)
        response = self.client.get(reverse("record_related_test:auth_group_change", args=[self.group.pk]))
        self.assertFalse(any(m.key.startswith("related") for m in response.context["ui_table_modules"]))


@override_settings(ROOT_URLCONF=URLS)
class ReadOnlyPageTests(TestCase):
    """The record page shows; the change view's other requests are the form."""

    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))
        self.group = Group.objects.create(name="Editors")
        self.url = reverse("record_actions_test:auth_group_change", args=[self.group.pk])

    def test_the_page_is_read_only_with_a_pencil_per_fieldset(self):
        response = self.client.get(self.url)
        self.assertTrue(response.context["ui_record"])
        body = response.content.decode().split('id="ui-detail"')[1]
        self.assertNotIn('name="name"', body)  # no field to type in
        self.assertIn(f'href="{self.url}?_edit=1" data-ui-drawer', body)  # an unnamed fieldset: the whole form
        # The pencil and Edit give the form's skeleton (ui/containers.py skeleton): it opens over one shaped like it.
        rows = re.search(rf'href="{re.escape(self.url)}\?_edit=1" data-ui-drawer data-ui-rows="([^"]+)"', body).group(1)
        self.assertGreaterEqual(response.content.decode().count(f'data-ui-rows="{rows}"'), 2)  # the header's Edit too
        self.assertNotIn("auth.Permission.None", body)  # a many-to-many value in words
        self.assertIn('hx-trigger="ui:saved from:body"', response.content.decode())

    def test_edit_and_container_requests_get_the_form(self):
        for query, headers in (({"_edit": "1"}, {}), ({}, {"X-UI-Container": "drawer"})):
            with self.subTest(query=query, headers=headers):
                response = self.client.get(self.url, query, headers=headers)
                self.assertNotIn("ui_record", response.context)
                self.assertContains(response, 'name="name"')
        self.assertEqual(self.client.get(self.url, {"_fieldset": "nothing-called-that"}).status_code, 404)

    def test_the_content_alone_for_its_own_refresh(self):
        response = self.client.get(self.url, headers={"HX-Request": "true", "HX-Target": "ui-detail"})
        html = response.content.decode()
        self.assertTrue(html.lstrip().startswith('<div id="ui-detail"'))
        self.assertIn('id="ui-detail-head" hx-swap-oob="true"', html)

    def test_queries_dont_grow_with_related_rows(self):
        def count():
            with CaptureQueriesContext(connection) as captured:
                self.client.get(reverse("record_related_test:auth_group_change", args=[self.group.pk]))
            return len(captured)

        for index in range(6):
            self.group.user_set.add(_user(f"first{index}"))
        count()  # warm: content types, the session
        few = count()
        for index in range(12):
            self.group.user_set.add(_user(f"more{index}"))
        self.assertEqual(count(), few)


@override_settings(ROOT_URLCONF=URLS)
class TimelineTests(TestCase):
    """ui/timeline.py: notes, audit events and the admin's log, one entry per save."""

    def setUp(self):
        self.boss = _user("boss", is_superuser=True)
        self.client.force_login(self.boss)
        self.group = Group.objects.create(name="Editors")
        self.url = reverse("record_actions_test:auth_group_change", args=[self.group.pk])

    def test_one_entry_per_save_with_the_logs_words(self):
        data = {"name": "Writers", "_ui_seen": ""}
        self.client.post(self.url + "?_edit=1", data)
        entries = timeline(_request(self.boss), self.group)
        changes = [e for e in entries if e.kind == "change"]
        self.assertEqual(len(changes), 1)  # the audit entry and the LogEntry of one save
        self.assertEqual(str(changes[0].body), "Changed name.")  # the field in lower case, as in a sentence
        self.assertEqual([e.kind for e in entries if e.kind == "created"], [])  # no creation timestamp on a group

    def test_events_with_their_summary_and_names_only_for_audit_readers(self):
        record("shop.group_sent", obj=self.group, request=_request(self.boss), details={"summary": "To 3 people"})
        event = next(e for e in timeline(_request(self.boss), self.group) if e.kind == "event")
        self.assertEqual((event.title, event.body, event.tone), ("Shop: group sent", "To 3 people", "ok"))
        self.assertIn("boss", event.by)
        viewer = _user("viewer", "view_group")
        hidden = next(e for e in timeline(_request(viewer), self.group) if e.kind == "event")
        self.assertEqual((hidden.by, hidden.href), ("A person", ""))

    def _refused_approval(self, object_id):
        """Someone with no access to groups tries the admin's "Approve group" on a group ID: 403, audited as denied."""
        self.client.force_login(_user("mallory"))
        response = self.client.post(reverse("record_actions_test:auth_group_approve", args=[object_id]))
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.boss)

    def test_a_refused_attempt_is_not_the_records_activity(self):
        self._refused_approval(self.group.pk)
        viewer = _user("viewer", "view_group")
        self.assertEqual([e.title for e in timeline(_request(viewer), self.group) if e.kind == "event"], [])
        page = self.client.get(reverse("record_actions_test:auth_group_history", args=[self.group.pk]))
        self.assertContains(page, "Tried “Approve group” on group")  # the audit trail's readers see the attempt
        (attempt,) = [e for e in timeline(_request(self.boss), self.group) if e.kind == "event"]
        self.assertEqual((attempt.title, attempt.tone), ("Tried “Approve group” on group", "bad"))
        self.assertIn("mallory", attempt.by)

    def test_nothing_from_before_the_record_existed(self):
        self._refused_approval(4242)  # no group 4242 yet
        later = Group.objects.create(pk=4242, name="Later")
        LogEntry.objects.create(  # added in the admin a minute later
            user=self.boss, content_type=ContentType.objects.get_for_model(Group), object_id="4242",
            object_repr="Later", action_flag=ADDITION, action_time=timezone.now() + dt.timedelta(minutes=1),
        )  # fmt: skip
        self.assertEqual([e.kind for e in timeline(_request(self.boss), later)], ["created"])

    def test_notes_are_signed_and_newest_first(self):
        Note.objects.create(record=self.group, author=self.boss, body="First")
        Note.objects.create(record=self.group, author=self.boss, body="**Second**")
        notes = [e for e in timeline(_request(self.boss), self.group) if e.kind == "note"]
        self.assertEqual([str(e.body) for e in notes], ["<strong>Second</strong>", "First"])
        self.assertTrue(all("boss" in e.by for e in notes))

    def test_a_note_is_escaped_before_it_is_marked(self):
        self.assertEqual(str(render_note("<b>x</b> **y** _z_\nnext")), "&lt;b&gt;x&lt;/b&gt; <strong>y</strong> <em>z</em><br>next")

    def test_the_history_page_reads_it(self):
        Note.objects.create(record=self.group, author=self.boss, body="Called them")
        response = self.client.get(reverse("record_actions_test:auth_group_history", args=[self.group.pk]))
        self.assertContains(response, "Called them")

    @override_settings(TIME_ZONE="Europe/Berlin")  # its own zone: a project's TIME_ZONE (Bucharest here) isn't the test's
    def test_dates_show_the_project_zone_and_utc(self):
        moment = timezone.make_aware(dt.datetime(2001, 2, 24, 10, 44))
        html = str(time_html(moment))
        self.assertIn(">24 Feb 2001, 10:44<", html)
        self.assertIn("<span>UTC</span><span>09:44</span>", html)
        self.assertIn('data-zone="Europe/Berlin"', html)


@override_settings(ROOT_URLCONF=URLS)
class NoteViewTests(TestCase):
    """Notes (`ui_notes`): writing needs the right to change the record; deleting is the author's."""

    def setUp(self):
        self.boss = _user("boss", is_superuser=True)
        self.client.force_login(self.boss)
        self.group = Group.objects.create(name="Editors")

    def _url(self, name, *args):
        return reverse(f"record_actions_test:auth_group_{name}", args=[self.group.pk, *args])

    def test_adding_answers_the_activity_and_the_pinned_note(self):
        response = self.client.post(self._url("note_add"), {"body": "Called **them**"}, headers={"HX-Request": "true"})
        html = response.content.decode()
        self.assertTrue(html.lstrip().startswith('<section class="el-module el-activity" id="ui-activity"'))
        self.assertIn('<div id="ui-rail-note" hx-swap-oob="true">', html)
        self.assertIn("Called <strong>them</strong>", html)
        note = Note.objects.on(self.group).get()
        self.assertEqual((note.author, note.pinned), (self.boss, True))

    def test_without_javascript_back_to_the_record(self):
        response = self.client.post(self._url("note_add"), {"body": "Hello"})
        change = reverse("record_actions_test:auth_group_change", args=[self.group.pk])
        self.assertRedirects(response, f"{change}#ui-activity", fetch_redirect_response=False)

    def test_an_empty_note_comes_back_with_its_error(self):
        response = self.client.post(self._url("note_add"), {"body": "  "}, headers={"HX-Request": "true"})
        self.assertContains(response, 'aria-invalid="true"')
        self.assertFalse(Note.objects.exists())

    def test_only_who_may_change_the_record_writes_and_pins(self):
        note = Note.objects.create(record=self.group, author=self.boss, body="Mine")
        self.client.force_login(_user("viewer", "view_group"))
        self.assertEqual(self.client.post(self._url("note_add"), {"body": "Hi"}).status_code, 403)
        self.assertEqual(self.client.post(self._url("note_pin", note.pk)).status_code, 403)
        page = self.client.get(reverse("record_actions_test:auth_group_change", args=[self.group.pk]))
        self.assertNotContains(page, "Add note")
        self.assertNotContains(page, self._url("note_pin", note.pk))

    def test_pinning_and_deleting(self):
        note = Note.objects.create(record=self.group, author=self.boss, body="Mine")
        self.client.post(self._url("note_pin", note.pk), headers={"HX-Request": "true"})
        note.refresh_from_db()
        self.assertFalse(note.pinned)
        dialog = self.client.get(self._url("note_delete", note.pk), headers={"X-UI-Container": "dialog"})
        self.assertContains(dialog, "Delete this note?")
        response = self.client.post(self._url("note_delete", note.pk), headers={"HX-Request": "true"})
        self.assertEqual((response.status_code, json.loads(response["HX-Trigger"])), (204, {"ui:saved": {}}))
        self.assertFalse(Note.objects.exists())

    def test_only_its_author_deletes_a_note(self):
        note = Note.objects.create(record=self.group, author=self.boss, body="Mine")
        self.client.force_login(_user("editor", "view_group", "change_group"))
        self.assertEqual(self.client.post(self._url("note_delete", note.pk)).status_code, 403)
        self.assertTrue(Note.objects.exists())

    def test_a_note_of_another_record_is_not_found(self):
        other = Group.objects.create(name="Others")
        note = Note.objects.create(record=other, author=self.boss, body="Theirs")
        self.assertEqual(self.client.post(self._url("note_pin", note.pk)).status_code, 404)

    def test_get_is_refused(self):
        self.assertEqual(self.client.get(self._url("note_add")).status_code, 405)


@override_settings(ROOT_URLCONF=URLS)
class ContainerContractTests(TestCase):
    """The record's dialogs answer R1's containers: the frame, 422 with the errors, saved() after it."""

    def setUp(self):
        self.boss = _user("boss", is_superuser=True)
        self.client.force_login(self.boss)
        self.group = Group.objects.create(name="Editors")

    def test_a_dialog_is_the_container_frame_and_a_page_without_javascript(self):
        note = Note.objects.create(record=self.group, author=self.boss, body="Mine")
        url = reverse("record_actions_test:auth_group_note_delete", args=[self.group.pk, note.pk])
        framed = self.client.get(url, headers={"X-UI-Container": "dialog"})
        self.assertContains(framed, "data-ui-frame")
        self.assertContains(framed, 'data-ui-size="sm"')
        self.assertContains(framed, "data-ui-submit")
        self.assertNotContains(framed, "<html")
        page = self.client.get(url)
        self.assertContains(page, "<html")
        self.assertContains(page, reverse("record_actions_test:auth_group_change", args=[self.group.pk]))

    def test_delete_says_why_it_cant_while_others_keep_the_record(self):
        protected_site_admin = state_site._registry[Group]
        request = _request(self.boss)
        with mock.patch(here(".ui.containers.delete_blocked"), return_value="Kept by others."):
            delete = next(a for a in object_actions(protected_site_admin, request, self.group) if a.danger)
            self.assertEqual(delete.disabled_reason, "Kept by others.")
            menu = row_menu(protected_site_admin, request, self.group)
        row_delete = next(a for section in menu for a in section.actions if a.danger)
        self.assertFalse(row_delete.disabled)  # a list row leaves it to the dialog: no walk of relations per row


@override_settings(ROOT_URLCONF=URLS)
class StripeHeaderTests(TestCase):
    """The header as Stripe draws it: the eyebrow, buttons without key chips, Edit where the admin puts it."""

    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))
        self.group = Group.objects.create(name="Editors")
        self.url = reverse("record_actions_test:auth_group_change", args=[self.group.pk])

    def test_the_breadcrumb_leads_back_to_the_list_and_the_eyebrow_is_opt_in(self):
        response = self.client.get(self.url)
        self.assertIsNone(response.context["ui_eyebrow"])
        self.assertNotContains(response, 'class="el-eyebrow"')
        head = response.content.decode().split('id="ui-detail-head"')[1].split("</header>")[0]
        self.assertIn(f'<a href="{reverse("record_actions_test:auth_group_changelist")}">', head)
        self.assertIn("Groups</a>", head)
        admin = actions_site._registry[Group]
        with mock.patch.object(type(admin), "ui_eyebrow", True):
            response = self.client.get(self.url)
        eyebrow = response.context["ui_eyebrow"]
        self.assertEqual((eyebrow.label, eyebrow.icon), ("group", "file"))
        self.assertContains(response, f'<p class="el-eyebrow"><a href="{eyebrow.href}">')
        self.assertNotContains(response, '<nav class="el-crumbs"')  # the eyebrow stands in for the list's crumb

    def test_a_shortcut_is_in_the_tooltip_not_a_chip(self):
        url = reverse("record_related_test:auth_group_change", args=[self.group.pk])  # Edit is a button there
        head = self.client.get(url).content.decode().split('id="ui-detail-head"')[1].split("</header>")[0]
        self.assertIn('data-ui-shortcut="e"', head)
        self.assertIn('data-tip="Shortcut: E"', head)
        self.assertNotIn('class="el-btn-kbd"', head.split('class="el-menu"')[0])

    def test_edit_in_the_menu_or_nowhere(self):
        admin = actions_site._registry[Group]
        request = _request(_user("editor", is_superuser=True))
        with mock.patch.object(type(admin), "ui_edit_action", "menu"):
            edit = next(a for a in object_actions(admin, request, self.group) if a.label == "Edit group")
            self.assertEqual(edit.group, "Actions")
            self.assertEqual(self.client.get(self.url).context["ui_details_edit"], "")
        with mock.patch.object(type(admin), "ui_edit_action", False):
            self.assertFalse(any(a.label == "Edit group" for a in object_actions(admin, request, self.group)))

    def test_the_activity_title_is_the_admins(self):
        admin = actions_site._registry[Group]
        with mock.patch.object(type(admin), "ui_activity_title", "Timeline", create=True):
            self.assertContains(self.client.get(self.url), '<h2 id="ui-activity-title">Timeline</h2>')

    def _columns(self):
        """Where "Recent activity" and "Events" are: (in the main column, in the right column after the rail)."""
        html = self.client.get(self.url).content.decode()
        main, side = html.split('<div class="el-record-side">')
        rail_end = side.index("</aside>")
        return (
            ("ui-activity" in main, "ui-events" in main),
            ('id="ui-activity"' in side[rail_end:], 'id="ui-events"' in side[rail_end:]),
        )

    def test_the_activity_sits_on_the_right_by_default(self):
        self.assertEqual(self._columns(), ((False, False), (True, True)))
        html = self.client.get(self.url).content.decode()
        activity = html.split('<div class="el-record-activity">')[1]
        self.assertIn('aria-label="Add note" data-tip="Add note"', activity.split("</h2>")[1].split("</div>")[0])

    def test_an_admin_keeps_the_activity_in_the_main_column(self):
        admin = actions_site._registry[Group]
        with mock.patch.object(type(admin), "ui_activity_aside", False):
            self.assertEqual(self._columns(), ((True, True), (False, False)))
            self.assertNotContains(self.client.get(self.url), 'class="el-record-activity"')
        with mock.patch.object(type(admin), "ui_activity_first", True):  # first in the main column, as a payment
            self.assertEqual(self._columns(), ((True, True), (False, False)))
            main = self.client.get(self.url).content.decode().split('<div class="el-record-main">')[1]
            self.assertEqual(main.index('<section class="el-module el-activity"'), main.index('<section class="el-module'))


@override_settings(ROOT_URLCONF=URLS)
class FieldDialogTests(TestCase):
    """One field in its own dialog ("Edit ✎" in the rail): the admin's form for it, only where the person may."""

    def setUp(self):
        self.boss = _user("boss", is_superuser=True)
        self.client.force_login(self.boss)
        self.choice = ColumnChoice.objects.create(user=self.boss, page="shop.order", hidden={})

    def _url(self, site, name):
        return reverse(f"{site}:admin_portal_columnchoice_field", args=[self.choice.pk, name])

    def test_it_saves_through_the_admin_and_logs_the_change(self):
        url = self._url("record_meta_test", "page")
        dialog = self.client.get(url, headers={"X-UI-Container": "dialog"})
        self.assertContains(dialog, "data-ui-frame")
        self.assertContains(dialog, 'name="page"')
        self.assertContains(dialog, "<span>Save</span>")  # a part of the record, saved where it is (as a section)
        response = self.client.post(url, {"page": "shop.invoice"}, headers={"HX-Request": "true"})
        self.assertEqual(response.status_code, 204)
        self.choice.refresh_from_db()
        self.assertEqual(self.choice.page, "shop.invoice")
        self.assertTrue(LogEntry.objects.filter(object_id=str(self.choice.pk), action_flag=CHANGE).exists())
        page = reverse("record_meta_test:admin_portal_columnchoice_change", args=[self.choice.pk])
        self.assertEqual(_saved_toasts(self.client, page), 1)

    def test_an_invalid_value_comes_back_with_its_error(self):
        response = self.client.post(self._url("record_meta_test", "page"), {"page": ""})
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, "List is required.", status_code=422)  # the theme's own required message

    def test_a_field_not_shown_read_only_or_unknown_has_no_dialog(self):
        for site, name in (("record_hidden_meta_test", "hidden"), ("record_readonly_meta_test", "hidden"),
                           ("record_meta_test", "nothing"), ("record_meta_test", "id")):  # fmt: skip
            with self.subTest(site=site, name=name):
                self.assertEqual(self.client.get(self._url(site, name)).status_code, 404)
                self.assertEqual(self.client.post(self._url(site, name), {name: "x"}).status_code, 403)

    def test_someone_who_may_only_view_gets_none(self):
        self.client.force_login(_user("viewer", "view_columnchoice"))
        self.assertEqual(self.client.post(self._url("record_meta_test", "page"), {"page": "x"}).status_code, 403)

    def test_the_locked_record_is_checked_again_before_the_save(self):
        with mock.patch(here(".ui.record.field_editable"), side_effect=[True, False]):
            response = self.client.post(self._url("record_meta_test", "page"), {"page": "shop.invoice"})
        self.assertEqual(response.status_code, 403)
        self.choice.refresh_from_db()
        self.assertEqual(self.choice.page, "shop.order")


@override_settings(ROOT_URLCONF=URLS)
class PageBlocksTests(TestCase):
    """The page's blocks for a Stripe-like record: form-only fieldsets, a breakdown, the phone's action bar."""

    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))
        self.group = Group.objects.create(name="Editors")
        self.url = reverse("record_related_test:auth_group_change", args=[self.group.pk])

    def test_a_form_only_fieldset_is_no_module_but_stays_in_the_form(self):
        admin = related_site._registry[Group]
        fieldsets = ((None, {"fields": ("name",), "classes": ("ui-form-only",)}), ("Rights", {"fields": ("permissions",)}))
        with mock.patch.object(type(admin), "fieldsets", fieldsets, create=True):
            page = self.client.get(self.url)
            self.assertEqual([m.title for m in page.context["ui_main_modules"]], ["Rights"])
            self.assertContains(self.client.get(self.url, {"_edit": "1"}), 'name="name"')

    def test_a_breakdown_draws_its_rows(self):
        from django.template.loader import render_to_string

        rows = [BreakdownRow("Payment amount", "€40.00 EUR"), BreakdownRow("Fees", "−€1.00 EUR", info="Kept"),
                BreakdownRow("Refunded amount", "−€5.00 EUR", children=(("Refund · 3 Jan", "−€5.00 EUR"),)),
                BreakdownRow("Net amount", "€34.00 EUR", total=True)]  # fmt: skip
        html = render_to_string("ui/record/breakdown.html", {"title": "Payment breakdown", "rows": rows})
        self.assertIn('<details class="el-bd-row el-bd-group">', html)
        self.assertIn('data-tip="Kept"', html)
        self.assertIn("el-bd-total", html)

    def test_the_phone_bar_has_the_first_action_and_the_rest(self):
        html = self.client.get(self.url).content.decode()
        bar = html.split('class="el-phone-bar"')[1].split("</div>\n")[0]
        self.assertIn("el-phone-primary", bar)
        self.assertIn("Edit group", bar)

    def test_only_a_menu_stays_in_the_header_without_a_phone_bar(self):
        with mock.patch.object(type(related_site._registry[Group]), "ui_edit_action", "menu", create=True):
            html = self.client.get(self.url).content.decode()
        self.assertNotIn('class="el-phone-bar"', html)
        self.assertIn("el-record-head is-menu-only", html)


class RailOrderTests(SimpleTestCase):
    """Below 1200 px one column, the rail first, on a phone too: a record's own numbers in the rail (a ui-aside
    fieldset, an aside card) sit right under the header there, with no class for a page to add."""

    def test_the_rail_comes_first_in_one_column_phones_included(self):
        css = (Path(__file__).resolve().parent.parent / "static/admin_portal/theme/ui.css").read_text(encoding="utf-8")
        first = re.findall(r"@media ([^{]*)\{[^@]*?\.el-record-rail\{order:-1\}", css)
        self.assertEqual(first, ["(max-width:1199.98px)"])
        self.assertEqual(css.count(".el-record-rail{order:"), 1)  # no other width (a phone) moves it back

    def test_a_rail_with_only_the_notes_empty_slot_takes_no_room(self):
        css = (Path(__file__).resolve().parent.parent / "static/admin_portal/theme/ui.css").read_text(encoding="utf-8")
        self.assertIn(".el-record-rail:not(:has(>:not(#ui-rail-note:empty))){display:none}", css)


@override_settings(ROOT_URLCONF=URLS)
class RailTests(TestCase):
    """The rail says each thing once: the public ID, one "Details", nothing the key facts or main column show."""

    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))
        self.group = Group.objects.create(name="Editors")
        self.url = reverse("record_related_test:auth_group_change", args=[self.group.pk])
        self.admin = related_site._registry[Group]

    def _labels(self, response):
        return [str(row.label) for row in response.context["ui_details_rows"]]

    def test_the_public_id_not_the_primary_key(self):
        with mock.patch.object(type(self.admin), "ui_id_field", "name", create=True):
            response = self.client.get(self.url)
        self.assertEqual(response.context["ui_details_rows"][0].value, "Editors")
        self.assertContains(response, '<span class="el-mono">Editors</span>')  # the header's ID

    def test_an_aside_details_fieldset_joins_the_rails_details(self):
        fieldsets = (("Group", {"fields": ("name",)}), ("Details", {"fields": ("name", "permissions"),
                                                                     "classes": ("ui-aside",)}))  # fmt: skip
        self.group.permissions.add(Permission.objects.get(codename="view_group"))
        with mock.patch.object(type(self.admin), "fieldsets", fieldsets, create=True):
            response = self.client.get(self.url)
        html = response.content.decode().split('aria-label="Summary"')[1]
        self.assertEqual(html.count(">Details</h2>"), 1)
        self.assertIn("Permissions", self._labels(response))
        self.assertEqual([m.title for m in response.context["ui_rail_modules"]], [])

    def test_what_the_key_facts_show_isnt_repeated(self):
        facts = [DetailRow("ID", "grp_1")]
        with mock.patch.object(type(self.admin), "get_ui_key_facts", return_value=facts, create=True):
            response = self.client.get(self.url)
        self.assertNotIn("ID", self._labels(response))

    def test_the_status_the_badge_says_isnt_a_row_again(self):
        from django.contrib.auth.models import User

        from ..ui import record

        class Admin:
            model = User
            ui_status_column = "active_badge"

            def get_list_display(self, request):
                return ("username", "active_badge")

            def active_badge(self, obj):
                return obj.is_active

            active_badge.admin_order_field = "is_active"
            active_badge.label = True

        self.assertEqual(record.status_field(Admin(), None), "is_active")
        Admin.ui_status_column = None
        Admin.get_list_display = lambda self, request: ("username", "is_staff")
        self.assertEqual(record.status_field(Admin(), None), "")
