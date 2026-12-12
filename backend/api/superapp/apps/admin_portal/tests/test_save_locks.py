"""A Save locks the record's row before it reads it, however the request names the record: Django takes the
client's `_to_field` (the primary key always passes), and that must not skip the lock (ui/seen.py lock_row,
ThemeAdminMixin.get_object, UIEditorMixin.get_object)."""

from contextlib import contextmanager
from unittest import mock

from django.contrib.auth.models import Group
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ..ui import editor, model_admin
from ..ui.seen import lock_row
from .test_editor import EDITOR
from .test_editor import _url as _editor_url
from .test_editor import _user
from .urls_editor import EditorGroupAdmin


class LockRowTests(TestCase):
    def test_by_the_field_the_request_names(self):
        Group.objects.create(name="Editors")
        with CaptureQueriesContext(connection) as queries:
            lock_row(Group, "Editors", "name")
        self.assertIn('WHERE "auth_group"."name" = \'Editors\'', queries[-1]["sql"])


@override_settings(ROOT_URLCONF="superapp.apps.admin_portal.tests.urls_record")
class ChangeFormSaveTests(TestCase):
    def test_a_to_field_still_locks(self):
        self.client.force_login(_user("boss", is_superuser=True))
        group = Group.objects.create(name="Editors")
        url = reverse("record_actions_test:auth_group_change", args=[group.pk])
        with mock.patch.object(model_admin, "lock_row", wraps=lock_row) as locked:
            self.client.post(url, {"name": "Writers", "_ui_seen": "", "_to_field": "id"})
        self.assertIn(mock.call(Group, str(group.pk), "id"), locked.call_args_list)
        group.refresh_from_db()
        self.assertEqual(group.name, "Writers")


@contextmanager
def stale_until_named(stale):
    """Every read that doesn't name a `_to_field` gives `stale` (the page, and reads before the Save's transaction);
    the Save's own read, which names one, gives the database: the draft was finalised in between."""
    real = EditorGroupAdmin.get_object

    def get_object(admin, request, object_id, from_field=None):
        return stale if from_field is None else real(admin, request, object_id, from_field)

    with mock.patch.object(EditorGroupAdmin, "get_object", get_object):
        yield


@override_settings(ROOT_URLCONF="superapp.apps.admin_portal.tests.urls_editor")
class EditorSaveTests(TestCase):
    def test_a_to_field_still_locks_and_asks_again(self):
        self.client.force_login(_user("boss", is_superuser=True))
        group = Group.objects.create(name="Draft")
        stale = Group.objects.get(pk=group.pk)
        group.name = "final group"  # finalised after the page was loaded
        group.save()
        data = {"name": "Changed", "_ui_editor": "autosave", "_to_field": "id"}
        with stale_until_named(stale), mock.patch.object(editor, "lock_row", wraps=lock_row) as locked:
            answer = self.client.post(_editor_url("editor", group.pk), data, headers=EDITOR)
        locked.assert_called_once_with(Group, str(group.pk), "id")
        self.assertEqual(answer.status_code, 409)
        group.refresh_from_db()
        self.assertEqual(group.name, "final group")
