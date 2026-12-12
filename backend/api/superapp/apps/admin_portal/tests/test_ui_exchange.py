"""Import and export (ui/data_exchange.py): the bounded formats, the upload store, the dialogs and pages,
permissions, the audit trail, the template files and the settings."""

import datetime as dt
import io
import json
import zipfile
from io import StringIO

import openpyxl
import tablib
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from import_export.formats.base_formats import CSV, JSON, TSV, XLSX
from import_export.tmp_storages import CacheStorage
from unfold.sites import UnfoldAdminSite

from ..admin import SuperAppModelAdmin
from ..audit.admin import describe
from ..audit.models import AuditEvent, Category, Result
from ..models import ExchangeUpload
from ..ui import exchange_formats as fmt
from ..ui.data_exchange import ImportColumn, describe_columns, template_file
from ..ui.exchange_formats import FileRefusedError
from ..ui.upload_store import DatabaseStorage, remove_expired
from .urls import ExchangeGroupResource, scoped_exchange_site

URLS = "superapp.apps.admin_portal.tests.urls"
HTMX = {"HX-Request": "true", "HX-Target": "modal-content"}
CONTAINER = {"HX-Request": "true", "X-UI-Container": "dialog"}


def _user(name, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    return user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})


def _xlsx(rows, headers=("id", "name")):
    return tablib.Dataset(*rows, headers=list(headers)).export("xlsx")


# --------------------------------------------------------------------------------------------------------- formats
class FormatTests(SimpleTestCase):
    """Each format reads a table and refuses what isn't one, in plain words."""

    def test_each_format_reads_a_table(self):
        rows = [{"id": "", "name": "Editors"}, {"id": "", "name": "Writers"}]
        files = {
            fmt.CsvFormat: "id,name\n,Editors\n,Writers\n",
            fmt.XlsxFormat: _xlsx([("", "Editors"), ("", "Writers")]),
            fmt.JsonFormat: json.dumps(rows),
            fmt.YamlFormat: "- id: ''\n  name: Editors\n- id: ''\n  name: Writers\n",
        }
        for format_class, data in files.items():
            with self.subTest(format_class.__name__):
                dataset = format_class(encoding="utf-8-sig").create_dataset(data)
                self.assertEqual(len(dataset), 2)
                self.assertEqual(dataset["name"], ["Editors", "Writers"])

    @override_settings(SUPERAPP_IMPORT_MAX_ROWS=2)
    def test_too_many_rows(self):
        three = [{"name": n} for n in "abc"]
        files = {
            fmt.CsvFormat: "name\na\nb\nc\n",
            fmt.XlsxFormat: _xlsx([("", "a"), ("", "b"), ("", "c")]),
            fmt.JsonFormat: json.dumps(three),
            fmt.YamlFormat: "- name: a\n- name: b\n- name: c\n",
        }
        for format_class, data in files.items():
            with self.subTest(format_class.__name__), self.assertRaisesMessage(FileRefusedError, "at most 2"):
                format_class().create_dataset(data)
        # the limit itself is fine
        self.assertEqual(len(fmt.CsvFormat().create_dataset("name\na\nb\n")), 2)

    def test_csv_read_errors_in_plain_words(self):
        with self.assertRaisesMessage(FileRefusedError, "The CSV file can't be read"):
            fmt.CsvFormat().create_dataset("name\n" + "x" * 200_000 + "\n")  # longer than the csv module's limit
        with self.assertRaisesMessage(FileRefusedError, "isn't UTF-8"):
            fmt.CsvFormat(encoding="utf-8-sig").create_dataset("name\nMüller\n".encode("latin-1"))

    @override_settings(SUPERAPP_IMPORT_MAX_UNPACKED_BYTES=1000)
    def test_an_excel_file_that_unpacks_to_too_much(self):
        with self.assertRaisesMessage(FileRefusedError, "unpacks to too much data"):
            fmt.XlsxFormat().create_dataset(_xlsx([("", "a")]))

    def test_a_zip_bomb_is_refused_before_it_is_opened(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("xl/worksheets/sheet1.xml", b"\0" * (60 * 1024 * 1024))
        self.assertLess(len(buffer.getvalue()), 1024 * 1024)  # small on the wire
        with self.assertRaisesMessage(FileRefusedError, "at most 50 MB"):
            fmt.XlsxFormat().create_dataset(buffer.getvalue())

    def test_not_an_excel_file(self):
        with self.assertRaisesMessage(FileRefusedError, "not an Excel"):
            fmt.XlsxFormat().create_dataset(b"id,name\n1,a\n")

    def test_json_must_be_a_flat_list_of_rows(self):
        deep = {"a": "x"}
        for _level in range(20):
            deep = {"a": deep}
        for data, words in (
            (json.dumps([deep]), "nested too deeply"),
            (json.dumps({"name": "a"}), "must be a list of rows"),
            ("[{", "The JSON file can't be read"),
        ):
            with self.subTest(words), self.assertRaisesMessage(FileRefusedError, words):
                fmt.JsonFormat().create_dataset(data)

    def test_yaml_aliases_and_depth_are_refused(self):
        laughs = 'a: &a ["x","x"]\nb: &b [*a,*a]\nc: [*b,*b]\n'
        with self.assertRaisesMessage(FileRefusedError, "anchors or aliases"):
            fmt.YamlFormat().create_dataset(laughs)
        deep = "- " + "[" * 20 + "]" * 20 + "\n"
        with self.assertRaisesMessage(FileRefusedError, "nested too deeply"):
            fmt.YamlFormat().create_dataset(deep)
        with self.assertRaisesMessage(FileRefusedError, "The YAML file can't be read"):
            fmt.YamlFormat().create_dataset("- name: [unclosed\n")

    def test_exports_neutralise_formulas(self):
        dataset = tablib.Dataset(("=1+1", "-5", "@SUM(A1)", "plain", "+49 30 1234"), headers=list("abcde"))
        csv_text = fmt.CsvFormat().export_data(dataset)
        self.assertIn("'=1+1,-5,'@SUM(A1),plain,'+49 30 1234", csv_text)
        sheet = openpyxl.load_workbook(io.BytesIO(fmt.XlsxFormat().export_data(dataset))).active
        self.assertEqual(sheet["A2"].value, "'=1+1")
        self.assertEqual(sheet["B2"].value, "-5")
        self.assertEqual(dataset[0][0], "=1+1")  # the dataset itself is untouched

    def test_an_export_imports_back_as_it_was(self):
        cells = ("=1+1", "-5", "@SUM(A1)", "plain", "+49 30 1234", "'quoted", "'-5")
        dataset = tablib.Dataset(cells, headers=list("abcdefg"))
        for format_class in (fmt.CsvFormat, fmt.XlsxFormat):
            with self.subTest(format_class.__name__):
                exported = format_class().export_data(dataset)
                exported = exported.encode() if isinstance(exported, str) else exported
                self.assertEqual(tuple(format_class().create_dataset(exported)[0]), cells)

    def test_formats_follow_the_projects_settings(self):
        self.assertEqual(fmt.import_formats(), fmt.FORMATS)
        self.assertEqual(fmt.export_formats(), fmt.FORMATS)
        with self.settings(IMPORT_EXPORT_FORMATS=[CSV, TSV]):
            self.assertEqual(fmt.bounded(fmt.import_formats()), [fmt.CsvFormat, TSV])
            self.assertEqual(fmt.bounded(fmt.export_formats()), [fmt.CsvFormat, TSV])
        with self.settings(IMPORT_EXPORT_FORMATS=[CSV], IMPORT_FORMATS=[XLSX, JSON], EXPORT_FORMATS=[JSON]):
            self.assertEqual(fmt.bounded(fmt.import_formats()), [fmt.XlsxFormat, fmt.JsonFormat])
            self.assertEqual(fmt.bounded(fmt.export_formats()), [fmt.JsonFormat])

    @override_settings(SUPERAPP_IMPORT_MAX_ROWS=10, SUPERAPP_IMPORT_MAX_BYTES=512 * 1024)
    def test_limits_are_settings(self):
        self.assertEqual((fmt.max_rows(), fmt.max_bytes()), (10, 512 * 1024))
        self.assertEqual(fmt.megabytes(fmt.max_bytes()), "0.5")
        self.assertEqual(fmt.max_unpacked_bytes(), fmt.DEFAULT_MAX_UNPACKED_BYTES)


# ---------------------------------------------------------------------------------------------------- upload store
class UploadStoreTests(TestCase):
    def test_save_read_remove(self):
        stored = DatabaseStorage(read_mode="rb")
        stored.save(b"id,name\n,Editors\n")
        self.assertEqual(len(stored.name), 32)
        self.assertEqual(DatabaseStorage(name=stored.name, read_mode="rb").read(), b"id,name\n,Editors\n")
        text = DatabaseStorage(name=stored.name, read_mode="r", encoding="utf-8-sig").read()
        self.assertEqual(text, "id,name\n,Editors\n")
        self.assertEqual(ExchangeUpload.objects.get(name=stored.name).size, 17)
        stored.remove()
        self.assertIsNone(DatabaseStorage(name=stored.name).read())
        self.assertFalse(ExchangeUpload.objects.exists())

    def test_text_is_stored_in_its_encoding(self):
        stored = DatabaseStorage(read_mode="r", encoding="utf-8")
        stored.save("name\nMüller\n")
        self.assertEqual(DatabaseStorage(name=stored.name, read_mode="r", encoding="utf-8").read(), "name\nMüller\n")

    @override_settings(SUPERAPP_IMPORT_UPLOAD_LIFETIME=3600)
    def test_expired_uploads_read_as_gone_and_are_cleaned_up(self):
        old = DatabaseStorage(read_mode="rb")
        old.save(b"old")
        ExchangeUpload.objects.filter(name=old.name).update(created_at=timezone.now() - dt.timedelta(hours=2))
        self.assertIsNone(DatabaseStorage(name=old.name, read_mode="rb").read())
        fresh = DatabaseStorage(read_mode="rb")
        fresh.save(b"fresh")  # each new upload removes the expired ones
        self.assertEqual(list(ExchangeUpload.objects.values_list("name", flat=True)), [fresh.name])
        self.assertEqual(remove_expired(), 0)

    def test_management_command(self):
        stored = DatabaseStorage(read_mode="rb")
        stored.save(b"old")
        ExchangeUpload.objects.update(created_at=timezone.now() - dt.timedelta(days=2))
        out = StringIO()
        call_command("clear_import_uploads", stdout=out)
        self.assertIn("Removed 1 import upload(s) older than 24 hours.", out.getvalue())
        self.assertFalse(ExchangeUpload.objects.exists())


# ---------------------------------------------------------------------------------------------- columns, templates
class ColumnTests(SimpleTestCase):
    def test_columns_from_the_resource_and_model(self):
        columns = {column.name: column for column in describe_columns(ExchangeGroupResource)}
        self.assertEqual(list(columns), ["id", "name"])
        self.assertFalse(columns["id"].required)
        self.assertIn("new row", str(columns["id"].help))
        self.assertTrue(columns["name"].required)
        self.assertIn("150 characters", str(columns["name"].help))

    def test_template_files(self):
        columns = [ImportColumn("id", "ID"), ImportColumn("name", "Name", True, "Editors", "The group's name.")]
        body, content_type = template_file(columns, "csv", "Groups")
        self.assertEqual((body.splitlines(), content_type), (["id,name", ",Editors"], "text/csv"))
        body, _type = template_file(columns, "json", "Groups")
        self.assertEqual(json.loads(body), [{"id": None, "name": "Editors"}])
        body, content_type = template_file(columns, "xlsx", "Groups")
        book = openpyxl.load_workbook(io.BytesIO(body))
        self.assertEqual(book.sheetnames, ["Groups", "Columns"])
        self.assertEqual(book["Columns"]["E3"].value, "The group's name.")
        # each template is read back by its own format
        for name in ("csv", "xlsx", "json", "yaml"):
            with self.subTest(name):
                data, _type = template_file(columns, name, "Groups")
                format_class = {"csv": fmt.CsvFormat, "xlsx": fmt.XlsxFormat}.get(
                    name, fmt.JsonFormat if name == "json" else fmt.YamlFormat
                )
                self.assertEqual(format_class(encoding="utf-8").create_dataset(data)["name"], ["Editors"])


# ----------------------------------------------------------------------------------------------- dialogs and pages
@override_settings(ROOT_URLCONF=URLS)
class ExchangePageTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("exchange-admin", is_staff=True, is_superuser=True))
        Group.objects.create(name="Editors")

    def _import(self, data, name="groups.csv", format_index=0, headers=HTMX, site="exchange_test"):
        return self.client.post(
            reverse(f"{site}:auth_group_import"),
            {"format": str(format_index), "resource": "0", "import_file": SimpleUploadedFile(name, data)},
            headers=headers,
        )

    def _confirm(self, preview, site="exchange_test"):
        confirm = preview.context["confirm_form"]
        data = {name: confirm[name].value() for name in confirm.fields}
        return self.client.post(reverse(f"{site}:auth_group_process_import"), data)

    def test_the_list_menu_opens_dialogs(self):
        body = self.client.get(reverse("exchange_test:auth_group_changelist")).content.decode()
        self.assertIn('href="/exchange-test/auth/group/import/" data-ui-dialog', body)  # a container
        self.assertIn('href="/exchange-test/auth/group/export/" data-ui-dialog', body)  # a container (ui/containers.py)

    def test_import_dialog_and_page(self):
        dialog = self.client.get(reverse("exchange_test:auth_group_import"), headers=HTMX)
        body = dialog.content.decode()
        self.assertNotIn("<html", body[:300].lower())
        self.assertIn('id="ui-import-form"', body)
        self.assertIn("Step 1 of 2", body)
        self.assertIn("Template (CSV)", body)
        self.assertIn('data-column="name"', body)
        self.assertIn('accept=".csv,.json,.xlsx,.yaml,.yml"', body)
        self.assertIn("Excel (XLSX)", body)
        page = self.client.get(reverse("exchange_test:auth_group_import")).content.decode()
        self.assertIn("<html", page.lower())
        self.assertIn("Import groups", page)
        self.assertIn('id="ui-import-form"', page)

    def test_import_in_a_container(self):
        url = reverse("exchange_test:auth_group_import")
        step1 = self.client.get(url, headers=CONTAINER)
        body = step1.content.decode()
        self.assertIn("data-ui-frame", body)
        self.assertIn('id="ui-import-form"', body)
        self.assertIn('enctype="multipart/form-data"', body)
        self.assertIn('hx-post="/exchange-test/auth/group/import/"', body)
        upload = SimpleUploadedFile("groups.csv", b"id,name\n,Writers\n", content_type="text/csv")
        preview = self.client.post(url, {"import_file": upload, "format": "0", "resource": "0"}, headers=CONTAINER)
        self.assertEqual(preview.status_code, 200)
        self.assertIn('id="ui-import-confirm"', preview.content.decode())
        self.assertIn("Confirm import", preview.content.decode())
        confirm = preview.context["confirm_form"]
        data = {name: confirm[name].value() for name in confirm.fields}
        done = self.client.post(reverse("exchange_test:auth_group_process_import"), data, headers=CONTAINER)
        self.assertEqual(done["HX-Redirect"], reverse("exchange_test:auth_group_changelist"))  # the list loads
        self.assertTrue(Group.objects.filter(name="Writers").exists())
        bad = self.client.post(url, {"format": "0", "resource": "0"}, headers=CONTAINER)
        self.assertEqual(bad.status_code, 422)  # the form again, with its problem (containers.invalid)
        self.assertIn('id="ui-import-form"', bad.content.decode())

    def test_export_dialog_and_page(self):
        dialog = self.client.get(reverse("exchange_test:auth_group_export"), headers=CONTAINER).content.decode()
        self.assertNotIn("<html", dialog[:300].lower())
        self.assertIn("data-ui-frame", dialog)
        self.assertIn('id="ui-export-form"', dialog)
        self.assertIn('hx-boost="false"', dialog)  # the download is a plain post
        self.assertIn('form="ui-export-form"', dialog)  # the footer's Export posts it
        self.assertIn("Exports the 1 row.", dialog)
        filtered = self.client.get(reverse("exchange_test:auth_group_export") + "?q=nobody", headers=CONTAINER)
        self.assertIn("This view has no rows", filtered.content.decode())
        page = self.client.get(reverse("exchange_test:auth_group_export")).content.decode()
        self.assertIn("Export groups", page)

    def test_import_preview_and_confirm(self):
        preview = self._import(b"id,name\n,Writers\n,Readers\n")
        body = preview.content.decode()
        self.assertIn('id="ui-import-confirm"', body)
        self.assertIn("2 new", body)
        self.assertFalse(Group.objects.filter(name="Writers").exists())  # nothing saved before Confirm
        self.assertEqual(ExchangeUpload.objects.count(), 1)  # the file waits in the database
        done = self._confirm(preview)
        self.assertRedirects(done, reverse("exchange_test:auth_group_changelist"), fetch_redirect_response=False)
        self.assertTrue(Group.objects.filter(name__in=["Writers", "Readers"]).count() == 2)
        self.assertFalse(ExchangeUpload.objects.exists())  # Confirm removed it
        event = AuditEvent.objects.get(action="data.import")
        self.assertEqual(
            (event.result, event.category, event.object_type), (Result.SUCCESS, Category.CHANGE, "auth.group")
        )
        self.assertEqual(event.details["new"], 2)
        self.assertEqual((event.details["format"], event.details["file"]), ("CSV", "groups.csv"))
        self.assertEqual(describe(event), "Imported")

    def test_xlsx_import(self):
        preview = self._import(_xlsx([("", "Writers")]), name="groups.xlsx", format_index=1)
        self.assertIn('id="ui-import-confirm"', preview.content.decode())
        self._confirm(preview)
        self.assertTrue(Group.objects.filter(name="Writers").exists())

    def test_rows_with_a_problem_are_left_out(self):
        preview = self._import(b"id,name\n,Writers\n,\n")
        body = preview.content.decode()
        self.assertIn("1 left out", body)
        self.assertIn('data-import-row="2"', body)
        self._confirm(preview)
        self.assertEqual(sorted(Group.objects.values_list("name", flat=True)), ["Editors", "Writers"])
        self.assertEqual(AuditEvent.objects.get(action="data.import").details["new"], 1)

    def test_a_refused_file_is_explained_and_recorded(self):
        with self.settings(SUPERAPP_IMPORT_MAX_ROWS=1):
            response = self._import(b"id,name\n,Writers\n,Readers\n")
        body = response.content.decode()
        self.assertIn("Too many rows: at most 1 per import.", body)
        self.assertNotIn('id="ui-import-confirm"', body)
        self.assertFalse(ExchangeUpload.objects.exists())  # the refused file isn't kept
        event = AuditEvent.objects.get(action="data.import")
        self.assertEqual(event.result, Result.FAILED)
        self.assertIn("Too many rows", event.details["refused"])

    @override_settings(SUPERAPP_IMPORT_MAX_BYTES=10)
    def test_a_file_over_the_size_limit(self):
        body = self._import(b"id,name\n,Writers\n").content.decode()
        self.assertIn("The file is too large", body)
        self.assertFalse(ExchangeUpload.objects.exists())

    def test_a_file_where_every_row_has_a_problem(self):
        body = self._import(b"id,name\n,\n").content.decode()
        self.assertIn("Some rows need a fix", body)
        event = AuditEvent.objects.get(action="data.import")
        self.assertEqual((event.result, event.details["preview"]), (Result.FAILED, True))
        self.assertFalse(ExchangeUpload.objects.exists())

    def test_confirm_for_a_file_no_longer_kept(self):
        preview = self._import(b"id,name\n,Writers\n")
        ExchangeUpload.objects.all().delete()
        response = self._confirm(preview)
        self.assertRedirects(response, reverse("exchange_test:auth_group_import"), fetch_redirect_response=False)
        self.assertFalse(Group.objects.filter(name="Writers").exists())

    def test_a_confirm_without_the_previews_fields_goes_back_to_choosing_the_file(self):
        response = self.client.post(reverse("exchange_test:auth_group_process_import"), {})
        self.assertRedirects(response, reverse("exchange_test:auth_group_import"), fetch_redirect_response=False)

    def test_export_downloads_and_is_recorded(self):
        response = self.client.post(
            reverse("exchange_test:auth_group_export"),
            {"format": "0", "resource": "0", "exchangegroupresource_id": "on", "exchangegroupresource_name": "on"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(f"groups-{timezone.localdate().isoformat()}.csv", response["Content-Disposition"])
        self.assertIn("Editors", b"".join(response.streaming_content).decode())  # CSV streams
        event = AuditEvent.objects.get(action="data.export")
        self.assertEqual((event.result, event.category), (Result.SUCCESS, Category.EXPORT))
        self.assertEqual((event.details["rows"], event.details["format"]), (1, "CSV"))
        self.assertEqual(describe(event), "Exported")

    def test_template_download(self):
        for name, content_type in (
            ("csv", "text/csv"),
            ("xlsx", "application/vnd.openxml"),
            ("yaml", "application/yaml"),
        ):
            with self.subTest(name):
                response = self.client.get(reverse("exchange_test:auth_group_import_template", args=[name]))
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response["Content-Type"].startswith(content_type))
                self.assertIn(f'filename="groups-import-template.{name}"', response["Content-Disposition"])
        missing = self.client.get(reverse("exchange_test:auth_group_import_template", args=["exe"]))
        self.assertEqual(missing.status_code, 404)

    def test_an_admins_own_refusal(self):
        response = self.client.get(reverse("refusing_exchange_test:auth_group_import"), headers=HTMX)
        self.assertEqual(response["HX-Redirect"], reverse("refusing_exchange_test:auth_group_changelist"))
        event = AuditEvent.objects.get(action="data.import")
        self.assertEqual(
            (event.result, event.details["refused"]), (Result.DENIED, "Groups come from the directory sync.")
        )

    def test_unfolds_list_keeps_the_librarys_pages(self):
        body = self.client.get(reverse("unfold_exchange_test:auth_group_import")).content.decode()
        self.assertNotIn('id="ui-import-form"', body)
        self.assertIn('name="import_file"', body)
        # ... with the same safety: the bounded formats and the upload in the database
        preview = self._import(b"id,name\n,Writers\n", headers={}, site="unfold_exchange_test")
        self.assertIn("confirm_form", preview.context)
        self.assertEqual(ExchangeUpload.objects.count(), 1)


def _own_middleware():
    """The project's middleware without that of its other apps: those (a tenant switch, a second factor) may answer a
    plain staff user before the admin does, and these tests are about the admin's answer."""
    return [
        name
        for name in settings.MIDDLEWARE
        if not name.startswith("superapp.apps.") or name.startswith("superapp.apps.admin_portal.")
    ]


@override_settings(ROOT_URLCONF=URLS, MIDDLEWARE=_own_middleware())
class ExchangePermissionTests(TestCase):
    def setUp(self):
        self.user = _user("clerk", is_staff=True)
        self.client.force_login(self.user)

    def _grant(self, *codenames):
        self.user.user_permissions.add(
            *Permission.objects.filter(content_type__app_label="auth", codename__in=codenames)
        )

    def test_no_permission_is_refused_and_recorded(self):
        self._grant("view_group")
        response = self.client.get(reverse("exchange_test:auth_group_import"))
        self.assertEqual(response.status_code, 403)
        event = AuditEvent.objects.get(action="data.import")
        self.assertEqual(event.result, Result.DENIED)
        upload = SimpleUploadedFile("groups.csv", b"id,name\n,Writers\n")
        posted = self.client.post(reverse("exchange_test:auth_group_import"), {"format": "0", "import_file": upload})
        self.assertEqual(posted.status_code, 403)
        self.assertFalse(Group.objects.exists())
        template = self.client.get(reverse("exchange_test:auth_group_import_template", args=["csv"]))
        self.assertEqual(template.status_code, 403)

    def test_view_permission_exports(self):
        self._grant("view_group")
        self.assertEqual(self.client.get(reverse("exchange_test:auth_group_export")).status_code, 200)
        body = self.client.get(reverse("exchange_test:auth_group_changelist")).content.decode()
        self.assertIn("/exchange-test/auth/group/export/", body)
        self.assertNotIn("/exchange-test/auth/group/import/", body)

    def test_add_or_change_permission_imports(self):
        """Each row then needs the permission it uses (test_exchange_access)."""
        self._grant("view_group")
        self.assertEqual(self.client.get(reverse("exchange_test:auth_group_import")).status_code, 403)
        self._grant("add_group")
        self.assertEqual(self.client.get(reverse("exchange_test:auth_group_import")).status_code, 200)

    def test_no_view_permission_no_export(self):
        response = self.client.get(reverse("exchange_test:auth_group_export"))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(AuditEvent.objects.get(action="data.export").result, Result.DENIED)

    @override_settings(IMPORT_EXPORT_IMPORT_PERMISSION_CODE="import", IMPORT_EXPORT_EXPORT_PERMISSION_CODE="export")
    def test_django_import_exports_own_permission_codes_still_apply(self):
        self._grant("view_group", "add_group", "change_group")
        self.assertEqual(self.client.get(reverse("exchange_test:auth_group_import")).status_code, 403)
        self.assertEqual(self.client.get(reverse("exchange_test:auth_group_export")).status_code, 403)


@override_settings(ROOT_URLCONF=URLS)
class ExportItemsTests(TestCase):
    """An "export selected" POST (`export_items`) names rows of this export only (get_valid_export_item_pks): the
    scoped admin exports only the groups named after the person."""

    def setUp(self):
        self.user = _user("ava", is_staff=True, is_superuser=True)
        self.client.force_login(self.user)
        self.mine = Group.objects.create(name=f"{self.user.get_username()} editors")
        self.theirs = Group.objects.create(name="ben editors")

    def _post(self, *items):
        fields = {"exchangegroupresource_id": "on", "exchangegroupresource_name": "on", "export_items": items}
        return self.client.post(reverse("scoped_exchange_test:auth_group_export"), {"format": "0", **fields})

    def test_a_named_row_of_this_export(self):
        rows = b"".join(self._post(str(self.mine.pk)).streaming_content).decode()
        self.assertIn(self.mine.name, rows)
        self.assertNotIn(self.theirs.name, rows)

    def test_a_row_out_of_scope_is_refused_like_a_missing_one(self):
        for value in (self.theirs.pk, 10**6, 2**63, "x"):
            with self.subTest(value):
                response = self._post(str(value))
                self.assertEqual(response.status_code, 200)
                self.assertFalse(response.has_header("Content-Disposition"))

    def test_the_choices_are_the_posted_rows_not_the_table(self):
        posted = [str(self.mine.pk)] * 989 + [str(self.theirs.pk)]
        request = RequestFactory().post("/", {"export_items": posted})
        request.user = self.user
        admin = scoped_exchange_site._registry[Group]
        self.assertEqual(list(admin.get_valid_export_item_pks(request)), [self.mine.pk])


# -------------------------------------------------------------------------------------------------------- settings
def _group_admin(**attributes):
    admin_class = type("GroupAdmin", (SuperAppModelAdmin,), {"__module__": "shop.admin", **attributes})
    return admin_class(Group, UnfoldAdminSite(name="exchange_settings_test"))


class ExchangeSettingsTests(SimpleTestCase):
    def test_defaults(self):
        admin = _group_admin()
        self.assertTrue(admin.ui_exchange_dialogs)
        self.assertEqual(admin.import_template_name, "ui/admin/import.html")
        self.assertEqual(admin.export_template_name, "ui/admin/export.html")
        self.assertIs(admin.get_tmp_storage_class(), DatabaseStorage)
        self.assertEqual(admin.get_import_formats(), fmt.FORMATS)
        self.assertEqual(admin.get_export_formats(), fmt.FORMATS)

    def test_the_projects_own_values_win(self):
        with self.settings(IMPORT_EXPORT_TMP_STORAGE_CLASS="import_export.tmp_storages.CacheStorage"):
            self.assertIs(_group_admin().get_tmp_storage_class(), CacheStorage)
        self.assertIs(_group_admin(tmp_storage_class=CacheStorage).get_tmp_storage_class(), CacheStorage)
        self.assertEqual(_group_admin(import_formats=[CSV]).get_import_formats(), [fmt.CsvFormat])
        with self.settings(IMPORT_FORMATS=[XLSX]):
            self.assertEqual(_group_admin().get_import_formats(), [fmt.XlsxFormat])

    def test_an_admin_can_keep_the_librarys_pages(self):
        admin = _group_admin(ui_exchange_dialogs=False)
        self.assertFalse(admin.ui_exchange_dialogs)
        self.assertNotEqual(admin.import_template_name, "ui/admin/import.html")

    def test_unfolds_list_and_own_templates_keep_the_librarys_pages(self):
        self.assertFalse(_group_admin(ordering_field="name").ui_exchange_dialogs)
        self.assertFalse(_group_admin(import_template_name="shop/import.html").ui_exchange_dialogs)
        self.assertFalse(_group_admin(ui_list=False).ui_exchange_dialogs)

    @override_settings(SUPERAPP_IMPORT_MAX_ROWS=0, SUPERAPP_IMPORT_UPLOAD_LIFETIME="1 day")
    def test_a_limit_that_is_no_limit_stops_the_check(self):
        from ..ui.checks import check_import_limits  # noqa: PLC0415

        self.assertEqual([problem.id for problem in check_import_limits()], ["admin_portal.E107"] * 2)


class ExportShownImportSetUpTests(SimpleTestCase):
    """Export what's shown, import if set up (the module's docstring)."""

    def setUp(self):
        from django.test import RequestFactory  # noqa: PLC0415

        self.request = RequestFactory().get("/")

    def test_import_only_with_a_resource_of_its_own(self):
        self.assertFalse(_group_admin().import_set_up())
        self.assertTrue(_group_admin(resource_classes=[ExchangeGroupResource]).import_set_up())
        self.assertFalse(_group_admin(resource_classes=[ExchangeGroupResource], ui_import=False).import_set_up())
        self.assertTrue(_group_admin(ui_import=True).import_set_up())

    def test_the_default_export_holds_the_shown_fields_and_no_secret(self):
        shown = {"list_display": ["name"], "fields": ["name", "permissions"]}
        self.assertEqual(_group_admin(**shown).default_export_fields(self.request), ["id", "name", "permissions"])
        self.assertEqual(_group_admin(list_display=["name"], fields=["name"]).default_export_fields(self.request),
                         ["id", "name"])  # permissions: not shown
        for secret in ({"secret_fields": ("name",)}, {"export_exclude": ("name",)},
                       {"export_secret_pattern": "^name$"}):
            with self.subTest(secret):
                self.assertNotIn("name", _group_admin(**shown, **secret).default_export_fields(self.request))
        resource = _group_admin(**shown).get_export_resource_classes(self.request)[0]
        self.assertEqual([field.column_name for field in resource().get_export_fields()], ["id", "name", "permissions"])
        named = _group_admin(resource_classes=[ExchangeGroupResource]).get_export_resource_classes(self.request)
        self.assertEqual(list(named), [ExchangeGroupResource])

    def test_the_secret_pattern(self):
        import re  # noqa: PLC0415

        from ..ui.data_exchange import EXPORT_SECRET_PATTERN  # noqa: PLC0415

        caught = ["password", "fcm_token", "client_secret", "playlist_api_key", "token_hash", "key_hash", "ip",
                  "ip_address", "device_last_ip", "visitor_ip", "session_id", "anonymous_session_id", "session_key"]
        kept = ["name", "description", "zip_code", "email", "listening_session", "shipping"]
        self.assertEqual([n for n in caught if not re.search(EXPORT_SECRET_PATTERN, n, re.IGNORECASE)], [])
        self.assertEqual([n for n in kept if re.search(EXPORT_SECRET_PATTERN, n, re.IGNORECASE)], [])


class GalleryExchangeTests(TestCase):
    """The gallery's sample dialogs draw the real templates."""

    def setUp(self):
        self.client.force_login(_user("gallery-admin", is_staff=True, is_superuser=True))

    def test_sample_dialogs(self):
        url = reverse("admin:ui_gallery")
        self.assertIn('id="g-exchange"', self.client.get(url).content.decode())
        body = self.client.get(f"{url}?part=import", headers=HTMX).content.decode()
        self.assertIn('id="ui-import-form"', body)
        self.assertIn('data-column="customer"', body)
        preview = self.client.post(f"{url}?part=import", headers=HTMX).content.decode()
        self.assertIn('id="ui-import-confirm"', preview)
        self.assertIn("1 left out", preview)
        export = self.client.get(f"{url}?part=export", headers=CONTAINER).content.decode()
        self.assertIn("data-ui-frame", export)
        self.assertIn("Default (5)", export)
        self.assertIn("All columns (6)", export)
        download = self.client.post(f"{url}?part=export", {"format": "0", "resource": "0"})
        self.assertIn("INV-2026-0042", download.content.decode())
        done = self.client.post(f"{url}?part=import-confirm")
        self.assertEqual(done.status_code, 302)
