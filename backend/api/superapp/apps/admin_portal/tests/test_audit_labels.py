from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils.translation import gettext_lazy

from ..audit import labels, record, register_action_labels
from ..audit.admin import describe
from ..audit.labels import humanize_action
from ..audit.models import Category


class HumanizeTests(SimpleTestCase):
    def test_area_and_verb(self):
        self.assertEqual(humanize_action("billing.export_ran"), "Billing: export ran")
        self.assertEqual(humanize_action("billing.invoice.send"), "Billing: invoice send")
        self.assertEqual(humanize_action("data-sync.full-run"), "Data sync: full run")

    def test_single_word(self):
        self.assertEqual(humanize_action("something_custom"), "Something custom")
        self.assertEqual(humanize_action("reindex"), "Reindex")

    def test_odd_keys_never_fail(self):
        self.assertEqual(humanize_action(".started"), "Started")
        self.assertEqual(humanize_action("jobs."), "Jobs")
        self.assertEqual(humanize_action("..."), "...")
        self.assertEqual(humanize_action(""), "")


@mock.patch.dict(labels._labels, clear=True)
class RegistryTests(SimpleTestCase):
    def test_registered_label_wins_over_the_fallback(self):
        register_action_labels({"billing.export_ran": gettext_lazy("Invoices exported")})
        self.assertEqual(labels.registered_label("billing.export_ran"), "Invoices exported")
        self.assertIsNone(labels.registered_label("billing.other"))

    def test_registering_again_replaces(self):
        register_action_labels({"jobs.run": "First"})
        register_action_labels({"jobs.run": "Second"})
        self.assertEqual(labels.registered_label("jobs.run"), "Second")

    def test_keys_must_be_strings(self):
        with self.assertRaises(ValueError):
            register_action_labels({"": "Empty"})
        with self.assertRaises(ValueError):
            register_action_labels({None: "None"})


@mock.patch.dict(labels._labels, clear=True)
class DescribeTests(TestCase):
    def test_custom_keys_are_readable(self):
        self.assertEqual(describe(record("billing.export_ran")), "Billing: export ran")
        self.assertEqual(describe(record("something_custom")), "Something custom")
        self.assertEqual(describe(record("reports.export", category=Category.EXPORT)), "Reports: export")

    def test_registered_after_recording(self):
        # Order-independent: the label is looked up when the entry is shown, not when it is recorded.
        event = record("billing.export_ran")
        register_action_labels({"billing.export_ran": "Invoices exported"})
        self.assertEqual(describe(event), "Invoices exported")

    def test_admin_keys_keep_their_names(self):
        group = Group.objects.create(name="Editors")
        added = record("auth.group.create", category=Category.CHANGE, obj=group)
        ran = record(
            "auth.group.action.archive",
            category=Category.ACTION,
            object_type="auth.group",
            details={"action": "Archive"},
        )
        self.assertEqual(describe(added), "Added: group")
        self.assertEqual(describe(ran), "Ran “Archive” on group")
        self.assertEqual(describe(record("auth.sign_in", category=Category.SIGN_IN)), "Signed in")

    def test_an_action_without_a_model_is_not_an_admin_action(self):
        event = record("billing.export_ran", category=Category.ACTION)
        self.assertEqual(describe(event), "Billing: export ran")

    def test_a_registered_label_can_rename_a_built_in_key(self):
        register_action_labels({"auth.sign_in": "Logged in"})
        self.assertEqual(describe(record("auth.sign_in", category=Category.SIGN_IN)), "Logged in")


@mock.patch.dict(labels._labels, clear=True)
class PageTests(TestCase):
    def test_the_list_shows_labels_and_keeps_the_key_as_title(self):
        user_model = get_user_model()
        value = "root@example.com" if "email" in user_model.USERNAME_FIELD else "root"
        root = user_model(
            **{user_model.USERNAME_FIELD: value, "is_active": True, "is_staff": True, "is_superuser": True}
        )
        root.set_password("audit-labels-password-1")
        root.save()
        record("billing.export_ran")
        record("crm.contacts_merged")
        register_action_labels({"crm.contacts_merged": "Contacts merged"})
        self.client.force_login(root)
        response = self.client.get(reverse("admin:admin_portal_auditevent_changelist"))
        self.assertContains(response, '<span title="billing.export_ran">Billing: export ran</span>', html=True)
        self.assertContains(response, '<span title="crm.contacts_merged">Contacts merged</span>', html=True)
