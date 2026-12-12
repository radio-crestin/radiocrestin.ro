"""Import and export on every admin, held to what each person may do there (ui/exchange_access.py), with
django-import-export's resource of every field or a resource the admin names. Each imported row is validated by the
model (`validating`), unless the resource's Meta says otherwise."""

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import models
from django.forms import ModelForm, PasswordInput, modelform_factory
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from import_export import resources
from unfold.sites import UnfoldAdminSite

from ..admin import SuperAppModelAdmin
from ..settings_groups.models.mail_settings import MailSettings
from ..ui.data_exchange import validating
from ..ui.exchange_access import _clean_through
from .file_models import Expense, ExpenseResource, FileModelsTestCase, LockedWhenApprovedForm, staff

URLS = "superapp.apps.admin_portal.tests.urls"
LIST_URLS = "superapp.apps.admin_portal.tests.urls_list"  # rail_test: users on a plain SuperAppModelAdmin
SITE = "expense_exchange_test"  # ExpenseAdmin: no resource of its own, status read-only, approval excluded


def _superuser(name="boss"):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    return user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_staff": True, "is_superuser": True})


def _url(name, site=SITE, model="admin_portal_expense"):
    return reverse(f"{site}:{model}_{name}")


def _preview(client, text, site=SITE, model="admin_portal_expense"):
    upload = SimpleUploadedFile("rows.csv", text.encode())
    return client.post(_url("import", site, model), {"format": "0", "resource": "0", "import_file": upload})


def _confirm(client, preview, site=SITE, model="admin_portal_expense"):
    confirm = preview.context["confirm_form"]
    return client.post(_url("process_import", site, model), {name: confirm[name].value() for name in confirm.fields})


def _problems(preview):
    """Each refused row's number and its problems, as the preview lists them."""
    return {row.number: row.error_dict for row in preview.context["result"].invalid_rows}


def _export(client, boxes, site=SITE, model="admin_portal_expense"):
    response = client.post(_url("export", site, model), {"format": "0", "resource": "0", **dict.fromkeys(boxes, "on")})
    return b"".join(response.streaming_content).decode("utf-8-sig").splitlines()


@override_settings(ROOT_URLCONF=URLS)
class ExportTests(FileModelsTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(_superuser())
        Expense.objects.create(subject="Taxi", approved=True)

    def test_every_admin_offers_both(self):
        page = self.client.get(_url("changelist")).content.decode()
        self.assertIn(_url("import"), page)
        self.assertIn(_url("export"), page)

    def test_only_the_fields_the_person_sees(self):
        boxes = [f"expenseresource_{name}" for name in ("id", "subject", "status", "approved")]
        rows = _export(self.client, boxes)
        self.assertEqual(rows[0], "id,subject,status")  # the approval is left out of the admin's form


@override_settings(ROOT_URLCONF=URLS)
class SecretExportTests(TestCase):
    def test_a_secret_never_appears_in_an_export(self):
        """SecretUserAdmin: email and first name are secrets, and the page shows no password."""
        get_user_model().objects.create(username="ava", email="ava-key@example.com", first_name="Keyholder")
        self.client.force_login(_superuser())
        dialog = self.client.get(_url("export", "secret_test", "auth_user")).content.decode()
        self.assertNotIn("userresource_email", dialog)
        boxes = [f"userresource_{name}" for name in ("id", "username", "email", "first_name", "password")]
        rows = _export(self.client, boxes, "secret_test", "auth_user")
        self.assertEqual(rows[0], "id,username")
        self.assertNotIn("ava-key@example.com", "\n".join(rows))
        self.assertNotIn("Keyholder", "\n".join(rows))


@override_settings(ROOT_URLCONF=URLS)
class PasswordTests(TestCase):
    """A user's password hash is never exported or imported: with Django's user admin (its form shows the hash as a
    disabled ReadOnlyPasswordHashField) and with a plain admin of users (the hash as a text field)."""

    def setUp(self):
        self.client.force_login(_superuser())
        self.ava = get_user_model().objects.create_user(username="ava", password="first-pass")
        self.hash = self.ava.password

    def test_never_exported(self):
        boxes = [f"userresource_{name}" for name in ("id", "username", "password")]
        for site in ("auth_user_test", "rail_test"):
            with self.subTest(site), self.settings(ROOT_URLCONF=URLS if site != "rail_test" else LIST_URLS):
                rows = _export(self.client, boxes, site, "auth_user")
                self.assertEqual(rows[0], "id,username")
                self.assertNotIn(self.hash, "\n".join(rows))

    def test_never_imported(self):
        forged = make_password("forged-pass")
        rows = f"id,username,password\n{self.ava.pk},ava,{forged}\n"
        preview = _preview(self.client, rows, "auth_user_test", "auth_user")
        self.assertEqual(preview.context["ui_ignored_columns"], ["password"])
        _confirm(self.client, preview, "auth_user_test", "auth_user")
        self.ava.refresh_from_db()
        self.assertEqual(self.ava.password, self.hash)


class SecretModelFieldTests(TestCase):
    """Secrets the model names (a settings group's `secret_fields`), or a form shows as a password, are hidden in
    every admin, also one that doesn't name them itself."""

    def setUp(self):
        self.request = RequestFactory().get("/")
        self.request.user = _superuser()

    def _export_order(self, model, **attributes):
        admin_class = type("PlainAdmin", (SuperAppModelAdmin,), {"__module__": __name__, **attributes})
        model_admin = admin_class(model, UnfoldAdminSite(name="secret_model_test"))
        return model_admin.get_export_resource_classes(self.request)[0]().get_export_order()

    def test_the_mail_relays_password(self):
        self.assertIn("username", self._export_order(MailSettings))
        self.assertNotIn("password", self._export_order(MailSettings))

    def test_a_field_shown_as_a_password(self):
        order = self._export_order(Group, formfield_overrides={models.CharField: {"widget": PasswordInput}})
        self.assertNotIn("name", order)

    def test_a_field_a_forms_init_shows_as_a_password(self):
        class NameAsPassword(ModelForm):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.fields["name"].widget = PasswordInput()

        self.assertIn("id", self._export_order(Group, form=NameAsPassword))
        self.assertNotIn("name", self._export_order(Group, form=NameAsPassword))


@override_settings(ROOT_URLCONF=URLS)
class ImportTests(FileModelsTestCase):
    def setUp(self):
        super().setUp()
        self.expense = Expense.objects.create(subject="Trip")

    def test_an_excluded_column_is_ignored_and_named(self):
        self.client.force_login(_superuser())
        preview = _preview(self.client, "subject,approved\nTaxi,1\n")
        self.assertEqual(preview.context["ui_ignored_columns"], ["approved"])
        self.assertContains(preview, "Not imported")
        _confirm(self.client, preview)
        self.assertFalse(Expense.objects.get(subject="Taxi").approved)

    def test_a_read_only_field_is_refused_unless_unchanged(self):
        self.client.force_login(_superuser())
        changed = _preview(self.client, f"id,subject,status\n{self.expense.pk},Trip,paid\n")
        self.assertIn("status", _problems(changed)[1])
        unchanged = _preview(self.client, f"id,subject,status\n{self.expense.pk},Train,draft\n")
        self.assertEqual(_problems(unchanged), {})
        _confirm(self.client, unchanged)
        self.expense.refresh_from_db()
        self.assertEqual((self.expense.subject, self.expense.status), ("Train", "draft"))

    def test_someone_who_may_only_add_cannot_change_a_row(self):
        self.client.force_login(staff("adder", "add_expense", "view_expense"))
        preview = _preview(self.client, f"id,subject\n{self.expense.pk},Renamed\n,Hotel\n")
        self.assertEqual(_problems(preview)[1], {"__all__": ["You may not change this expense."]})
        _confirm(self.client, preview)
        self.assertEqual(set(Expense.objects.values_list("subject", flat=True)), {"Trip", "Hotel"})

    def test_a_field_the_form_disables_is_never_set(self):
        """LockedSubjectExpenseAdmin's get_form disables the subject: refused when it differs, as a read-only field."""
        self.client.force_login(_superuser())
        changed = _preview(self.client, f"id,subject\n{self.expense.pk},Renamed\n", "locked_expense_test")
        self.assertIn("subject", _problems(changed)[1])
        _confirm(self.client, _preview(self.client, f"id,subject\n{self.expense.pk},Trip\n", "locked_expense_test"),
                 "locked_expense_test")  # fmt: skip
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.subject, "Trip")

    def test_a_field_the_form_disables_for_this_record_is_never_set(self):
        """LockedWhenApprovedForm locks an approved expense's subject in its __init__; an unapproved one stays open."""
        self.client.force_login(_superuser())
        approved = Expense.objects.create(subject="Hotel", approved=True)
        rows = f"id,subject\n{approved.pk},Renamed\n{self.expense.pk},Train\n"
        preview = _preview(self.client, rows, "approval_locked_test")
        self.assertEqual(_problems(preview), {1: {"subject": ["This can't be changed on this expense."]}})
        _confirm(self.client, preview, "approval_locked_test")
        approved.refresh_from_db()
        self.expense.refresh_from_db()
        self.assertEqual((approved.subject, self.expense.subject), ("Hotel", "Train"))

    def test_cleaning_never_unlocks_a_field_the_form_disables(self):
        """Should a row's value reach the cleaning for a field its form disables, it is refused, not cleaned as the
        disabled field's initial."""
        approved = Expense(subject="Hotel", approved=True)
        row_form = modelform_factory(Expense, form=LockedWhenApprovedForm, fields=("subject", "status"))
        problems = _clean_through(row_form, approved, {"subject": "Renamed"})
        self.assertIn("subject", problems)
        self.assertEqual(approved.subject, "Hotel")

    def test_a_delete_needs_the_delete_permission(self):
        row = f"id,subject,delete\n{self.expense.pk},Trip,1\n"
        self.client.force_login(staff("editor", "add_expense", "change_expense", "view_expense"))
        refused = _preview(self.client, row, "deleting_expense_test")
        self.assertEqual(_problems(refused)[1], {"__all__": ["You may not delete this expense."]})
        self.client.force_login(staff("remover", "change_expense", "view_expense", "delete_expense"))
        _confirm(self.client, _preview(self.client, row, "deleting_expense_test"), "deleting_expense_test")
        self.assertFalse(Expense.objects.filter(pk=self.expense.pk).exists())

    def test_a_row_the_model_refuses_is_not_imported(self):
        """ExpenseResource doesn't ask for clean_model_instances; Expense.subject holds 50 characters, which SQLite
        doesn't check."""
        self.client.force_login(_superuser())
        too_long = "x" * 51
        preview = _preview(self.client, f"id,subject\n,{too_long}\n", "import_files_resource_test")
        self.assertContains(preview, "at most 50 characters")
        self.assertIsNone(preview.context.get("confirm_form"))  # nothing left to import
        self.assertFalse(Expense.objects.filter(subject=too_long).exists())


@override_settings(ROOT_URLCONF=URLS)
class ScopedTests(TestCase):
    """ScopedExchangeGroupAdmin: each person has only the groups named after them."""

    def setUp(self):
        self.client.force_login(_superuser("ava"))
        self.mine = Group.objects.create(name="ava editors")
        self.theirs = Group.objects.create(name="ben editors")

    def test_an_import_cant_reach_another_persons_row(self):
        rows = f"id,name\n{self.theirs.pk},ava took it\n"
        preview = _preview(self.client, rows, "scoped_exchange_test", "auth_group")
        self.assertIn("Leave it empty to add one.", str(_problems(preview)[1]["id"]))
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.name, "ben editors")

    def test_an_export_has_only_their_rows(self):
        boxes = ["exchangegroupresource_id", "exchangegroupresource_name"]
        rows = _export(self.client, boxes, "scoped_exchange_test", "auth_group")
        self.assertEqual(rows[1:], [f"{self.mine.pk},ava editors"])


class ValidatingTests(SimpleTestCase):
    def test_a_resource_keeps_its_own_choice(self):
        class Unchecked(resources.ModelResource):
            class Meta:
                model = Expense
                clean_model_instances = False

        self.assertTrue(validating(ExpenseResource)._meta.clean_model_instances)
        self.assertEqual(validating(ExpenseResource)._meta.fields, ExpenseResource._meta.fields)
        self.assertFalse(validating(Unchecked)._meta.clean_model_instances)
