"""A Save carrying django-admin-confirm's `_confirmation_received` is an ordinary Save. SuperAppModelAdmin no longer
mixes in AdminConfirmMixin, whose "Yes, I'm sure" restored a file and a record staged under cache keys every user
shares and saved them, before the admin's permission checks and outside the change view's transaction."""

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from ..package import here
from .file_models import Expense, FileModelsTestCase, staff

SITE = "confirmed_files_test"


def _url(name, *args):
    return reverse(f"{SITE}:admin_portal_expense_{name}", args=args)


@override_settings(ROOT_URLCONF=here(".tests.urls"))
class ConfirmationReceivedTests(FileModelsTestCase):
    def setUp(self):
        super().setUp()
        self.other = Expense.objects.create(subject="Hotel", attachment=ContentFile(b"hotel", name="hotel.txt"))
        self.kept = self.other.attachment.name
        self.client.raise_request_exception = False  # the answer is checked, whatever it is

    def _stage(self, user, **fields):
        """A Save asking for admin-confirm's confirmation (`_confirm_add`): it used to cache the record and its file."""
        self.client.force_login(user)
        upload = SimpleUploadedFile("mine.txt", b"mine")
        self.client.post(_url("add"), {"subject": "Taxi", "attachment": upload, "_confirm_add": "True", **fields})

    def _assert_other_unchanged(self):
        self.other.refresh_from_db()
        self.assertEqual((self.other.subject, self.other.attachment.name), ("Hotel", self.kept))
        self.assertTrue(default_storage.exists(self.kept))

    def test_someone_who_may_only_add_cannot_put_their_file_on_another_row(self):
        self._stage(staff("adder", "add_expense", "view_expense"))
        with self.captureOnCommitCallbacks(execute=True):  # django-cleanup deletes a replaced file on commit
            received = {"subject": "Hotel", "_confirmation_received": "True"}
            response = self.client.post(_url("change", self.other.pk), received)
        self._assert_other_unchanged()
        self.assertEqual(response.status_code, 403)

    def test_someone_without_permission_cannot_save_another_persons_staged_record(self):
        self._stage(staff("editor", "add_expense", "change_expense", "view_expense"), _saveasnew="True")
        self.client.force_login(staff("nobody"))
        received = {"subject": "Taxi", "_confirmation_received": "True", "_saveasnew": "True"}
        response = self.client.post(_url("change", self.other.pk), received)
        self._assert_other_unchanged()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Expense.objects.filter(subject="Taxi").count(), 1)  # the editor's own Save, once
