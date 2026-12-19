"""Duplicate (ui/editor.py, duplicate_object) makes the copy as the person's own add would: read-only and excluded
fields take their defaults, line items come only where they may add them, with what the inline's form sets. Files
stay with the original: the copy and its line items start without them, so clearing the copy's files never makes
django-cleanup delete the original's."""

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import override_settings
from django.urls import reverse

from ..package import here
from .file_models import Expense, ExpenseLine, FileModelsTestCase, staff

URLS = here(".tests.urls")


@override_settings(ROOT_URLCONF=URLS)
class DuplicateFilesTests(FileModelsTestCase):
    def setUp(self):
        super().setUp()
        user_model = get_user_model()
        name = "duplicator@example.com" if "email" in user_model.USERNAME_FIELD else "duplicator"
        self.client.force_login(
            user_model.objects.create(**{user_model.USERNAME_FIELD: name, "is_staff": True, "is_superuser": True})
        )
        self.original = Expense.objects.create(subject="Trip", attachment=ContentFile(b"trip", name="trip.txt"))
        self.line = ExpenseLine.objects.create(
            expense=self.original, title="Taxi", attachment=ContentFile(b"taxi", name="taxi.txt")
        )
        self.client.post(reverse("duplicate_files_test:admin_portal_expense_duplicate", args=[self.original.pk]))
        self.copy = Expense.objects.exclude(pk=self.original.pk).get()

    def test_the_copy_and_its_lines_start_without_files(self):
        self.assertEqual((self.copy.subject, self.copy.attachment.name), ("Trip", ""))
        self.assertEqual([(line.title, line.attachment.name) for line in self.copy.lines.all()], [("Taxi", "")])

    def test_clearing_the_copys_files_keeps_the_originals(self):
        copied_line = self.copy.lines.get()
        with self.captureOnCommitCallbacks(execute=True):  # django-cleanup deletes once the change commits
            self.copy.attachment = ""
            self.copy.save()
            copied_line.attachment = ""
            copied_line.save()
        self.assertTrue(default_storage.exists(self.original.attachment.name))
        self.assertTrue(default_storage.exists(self.line.attachment.name))


@override_settings(ROOT_URLCONF=URLS)
class DuplicateAsAnAddTests(FileModelsTestCase):
    def setUp(self):
        super().setUp()
        self.original = Expense.objects.create(subject="Trip", status="paid", approved=True)
        ExpenseLine.objects.create(expense=self.original, title="Taxi", quantity=2, price=30)

    def _duplicate(self, *codenames):
        """Duplicate by someone who may add and view expenses (and view their line items), not change them."""
        self.client.force_login(staff("duplicator", "add_expense", "view_expense", "view_expenseline", *codenames))
        url = reverse("duplicate_files_test:admin_portal_expense_duplicate", args=[self.original.pk])
        self.assertEqual(self.client.post(url).status_code, 302)
        return Expense.objects.exclude(pk=self.original.pk).get()

    def test_read_only_and_excluded_fields_take_their_defaults(self):
        copy = self._duplicate()
        self.assertEqual((copy.subject, copy.status, copy.approved), ("Trip", "draft", False))

    def test_line_items_only_where_the_person_may_add_them(self):
        self.assertFalse(self._duplicate().lines.exists())

    def test_a_line_item_keeps_only_what_its_form_sets(self):
        copy = self._duplicate("add_expenseline")
        self.assertEqual([(line.title, line.quantity, line.price) for line in copy.lines.all()], [("Taxi", 2, 0)])
