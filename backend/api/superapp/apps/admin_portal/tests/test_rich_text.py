"""Rich text is opt-in per field (admin/rich_text.py): a TextField of a SuperAppModelAdmin or inline is unfold's plain
textarea, and one the admin names in ``rich_text_fields`` (or gives RichTextWidget through ``formfield_overrides``)
edits in unfold's rich-text editor on the Trix this component vendors (widgets/rich_text.py), inside a box Alpine and
htmx skip. In inline rows added in the browser the editor is tied to its own row's field, and Duplicate copies the
value: the scripts' behaviour is checked in headless Chromium, the tests here hold their wiring."""

import re
from pathlib import Path

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.staticfiles import finders
from django.db import models
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.test.html import parse_html
from django.urls import reverse
from django.utils.text import Truncator
from unfold.sites import UnfoldAdminSite
from unfold.widgets import UnfoldAdminTextareaWidget

from .. import settings as admin_portal_settings
from ..admin import SuperAppModelAdmin, SuperAppStackedInline, SuperAppTabularInline
from ..package import here
from ..widgets import RichTextWidget
from ..widgets.rich_text import plain_text, shows_rich_text

URLS = here(".tests.urls")
OUR_TRIX = "admin_portal/vendor/trix/trix.umd.min.js"
UNFOLDS_TRIX = ("unfold/forms/js/trix/trix.js", "unfold/forms/css/trix/trix.css")
OUR_SCRIPT = "admin_portal/js/rich_text.js"
EDITOR_BOX = "<div x-ignore hx-disable data-rich-text>"
STATIC = Path(__file__).resolve().parents[1] / "static/admin_portal"
SITE = UnfoldAdminSite(name="rich_text_unit_test")


class EveryTextFieldRichAdmin(SuperAppModelAdmin):
    fields = ("change_message",)
    formfield_overrides = {**SuperAppModelAdmin.formfield_overrides, models.TextField: {"widget": RichTextWidget}}


class RichTextReadAdmin(SuperAppModelAdmin):
    rich_text_fields = ("change_message",)


class EntriesStackedInline(SuperAppStackedInline):
    model = LogEntry
    fields = ("change_message",)


class EntriesTabularInline(SuperAppTabularInline):
    model = LogEntry
    fields = ("change_message",)


class MisspelledAdmin(SuperAppModelAdmin):
    rich_text_fields = ("change_mesage",)


class MisspelledInline(SuperAppStackedInline):
    model = LogEntry
    rich_text_fields = ("change_message", "bodyy")


class UserWithMisspelledInlineAdmin(SuperAppModelAdmin):
    inlines = (MisspelledInline,)


class OneNameAdmin(SuperAppModelAdmin):
    rich_text_fields = "change_message"  # a string, not a tuple


def _superuser():
    user_model = get_user_model()
    name = "rich-text@example.com" if "email" in user_model.USERNAME_FIELD else "rich-text"
    return user_model.objects.create(**{user_model.USERNAME_FIELD: name, "is_staff": True, "is_superuser": True})


@override_settings(ROOT_URLCONF=URLS, SECURE_CSP=admin_portal_settings.strict_csp(), SECURE_CSP_REPORT_ONLY={})
class RichTextEditorTests(TestCase):
    def setUp(self):
        self.user = _superuser()
        self.client.force_login(self.user)
        self.entry = LogEntry.objects.create(user=self.user, action_flag=1, object_repr="x", change_message="<p>Hi</p>")

    def edit_page(self, site):
        return self.client.get(reverse(f"{site}:admin_logentry_change", args=[self.entry.pk]) + "?_edit=1")

    def test_a_text_field_is_a_plain_textarea_by_default(self):
        body = self.edit_page("plain_text_test").content.decode()

        self.assertRegex(body, r'<textarea name="change_message"[^>]*>\s*&lt;p&gt;Hi&lt;/p&gt;</textarea>')
        self.assertNotIn("<trix-editor", body)
        for path in (OUR_TRIX, *UNFOLDS_TRIX):
            self.assertNotIn(path, body)

    def test_an_opted_in_field_edits_in_the_vendored_trix_inside_a_box_alpine_and_htmx_skip(self):
        body = self.edit_page("rich_text_test").content.decode()

        self.assertIn(EDITOR_BOX, body)
        self.assertLess(body.index(EDITOR_BOX), body.index('<trix-editor input="wysiwyg-change_message"'))
        self.assertIn(f'src="/static/{OUR_TRIX}"', body)
        self.assertIn('href="/static/admin_portal/vendor/trix/trix.css"', body)
        self.assertLess(body.index(OUR_TRIX), body.index("unfold/forms/js/trix.config.js"))
        self.assertLess(body.index(OUR_TRIX), body.index(f'src="/static/{OUR_SCRIPT}"'))
        for path in UNFOLDS_TRIX:
            self.assertNotIn(path, body)

    def test_the_whole_editor_is_one_box_alpine_and_htmx_skip(self):
        box = parse_html(RichTextWidget().render("body", "<p>Hi</p>"))

        self.assertEqual(box.name, "div")
        self.assertEqual(box.attributes, [("data-rich-text", ""), ("hx-disable", ""), ("x-ignore", "")])
        toolbar, value, editor = box.children
        self.assertEqual((toolbar.name, value.name, editor.children[0].name), ("template", "input", "trix-editor"))

    def test_an_inline_rows_summary_shows_the_words_cut_never_the_html(self):
        words = "Team " + "plan " * 30
        self.entry.change_message = f"<div>{words}</div><h2>Big&nbsp;news</h2>"
        self.entry.save()
        page = self.client.get(reverse("rich_text_test:auth_user_change", args=[self.user.pk]) + "?_edit=1")

        row = re.search(r'data-inline-row="[^"]*-0".*?data-inline-title>(.*?)</span>', page.content.decode(), re.S)
        title = row.group(1)
        self.assertEqual(title, Truncator(" ".join(words.split()) + " Big news").chars(80))
        self.assertEqual(len(title), 80)

    def test_formfield_overrides_with_the_widget_still_give_the_editor(self):
        form = EveryTextFieldRichAdmin(LogEntry, SITE).get_form(self.request())

        self.assertIsInstance(form.base_fields["change_message"].widget, RichTextWidget)
        self.assertIn(OUR_TRIX, str(form().media))
        self.assertTrue(str(form()["change_message"]).startswith(EDITOR_BOX))

    def test_inlines_opt_in_the_same_way(self):
        for inline in (EntriesStackedInline, EntriesTabularInline):
            rich = type(f"Rich{inline.__name__}", (inline,), {"rich_text_fields": ("change_message",)})
            for admin, widget in ((inline, UnfoldAdminTextareaWidget), (rich, RichTextWidget)):
                with self.subTest(admin.__name__):
                    formset = admin(get_user_model(), SITE).get_formset(self.request())
                    self.assertIsInstance(formset.form.base_fields["change_message"].widget, widget)

    def test_the_vendored_file_is_trix_2_1_21(self):
        found = finders.find(OUR_TRIX)
        with open(found, encoding="utf-8") as script:
            self.assertIn("Trix 2.1.21", script.read(64))

    def request(self):
        request = RequestFactory().get("/")
        request.user = self.user
        return request


class InlineRowScriptTests(SimpleTestCase):
    """An editor in an inline row added in the browser (static/admin_portal/js/rich_text.js), and the theme's own
    inline rows (themes/base/js/components/container_inlines.js, built into ui.js)."""

    def test_a_row_added_by_djangos_or_unfolds_script_gets_an_editor_of_its_own(self):
        script = (STATIC / "js/rich_text.js").read_text(encoding="utf-8")
        self.assertIn('document.addEventListener("formset:added"', script)  # both scripts send it for a new row
        self.assertIn('querySelectorAll("[data-rich-text]").forEach(renew)', script)
        self.assertIn('editor.setAttribute("input", field.id)', script)  # its own row's field
        self.assertIn('querySelectorAll("trix-toolbar").forEach((toolbar) => toolbar.remove())', script)
        self.assertIn("renameBack(", script)  # the empty form's field, renamed through Trix's name property

    def test_the_themes_rows_tie_and_duplicate_an_editors_field(self):
        built = (STATIC / "theme/ui.js").read_text(encoding="utf-8")
        self.assertIn('"aria-describedby","input"', built)  # a new or renumbered row's editor names its own field
        self.assertRegex(built, r'querySelectorAll\("trix-editor"\)\]\.find\(')  # Duplicate finds the original's
        self.assertIn(".inputElement.value=", built)  # and sets the copy's field

    def test_back_puts_a_rows_rich_text_back(self):
        built = (STATIC / "theme/ui.js").read_text(encoding="utf-8")
        self.assertRegex(built, r'richText:\[\.\.\.\w+\.querySelectorAll\("trix-editor"\)\]\.map')  # its snapshot

    def test_a_summary_reads_an_editors_words(self):
        built = (STATIC / "theme/ui.js").read_text(encoding="utf-8")
        self.assertIn(".getDocument().toString()", built)  # Trix's text, never the stored HTML


class RichTextFieldsCheckTests(SimpleTestCase):
    """rich_text_fields names fields of the admin's model (admin_portal.E005, Django's admin checks)."""

    def errors(self, admin, model):
        return [error for error in admin(model, SITE).check() if error.id == "admin_portal.E005"]

    def test_an_unknown_name_is_an_error_naming_the_admin_and_the_name(self):
        (error,) = self.errors(MisspelledAdmin, LogEntry)
        self.assertIs(error.obj, MisspelledAdmin)
        self.assertEqual(
            error.msg, "MisspelledAdmin.rich_text_fields names 'change_mesage', not a field of admin.LogEntry."
        )

    def test_an_inlines_unknown_name_too(self):
        (error,) = self.errors(UserWithMisspelledInlineAdmin, get_user_model())
        self.assertIs(error.obj, MisspelledInline)
        self.assertIn("MisspelledInline.rich_text_fields names 'bodyy'", error.msg)

    def test_a_string_is_an_error(self):
        (error,) = self.errors(OneNameAdmin, LogEntry)
        self.assertEqual(error.msg, "OneNameAdmin.rich_text_fields must be a list or tuple of field names.")

    def test_fields_of_the_model_pass(self):
        named = type("NamedAdmin", (SuperAppModelAdmin,), {"rich_text_fields": ["change_message"]})
        for admin in (named, EveryTextFieldRichAdmin):
            self.assertEqual(self.errors(admin, LogEntry), [])


STORED = '<div>Hi <strong>there</strong></div><div>&lt;b&gt; second<img src="x" onerror="alert(1)"></div>'
READ = '<span class="whitespace-pre-line">Hi there\n&lt;b&gt; second</span>'  # its words, a block per line, escaped


@override_settings(ROOT_URLCONF=URLS, SECURE_CSP=admin_portal_settings.strict_csp(), SECURE_CSP_REPORT_ONLY={})
class RichTextReadTests(TestCase):
    """Where a record is read, a rich-text field shows its words (widgets/rich_text.py rich_text_html, plain_text):
    never its markup, escaped or not."""

    def setUp(self):
        self.user = _superuser()
        self.entry = LogEntry.objects.create(user=self.user, action_flag=1, object_repr="x", change_message=STORED)

    def read(self, site, user, name="change"):
        self.client.force_login(user)
        args = [self.entry.pk] if name == "change" else []
        return self.client.get(reverse(f"{site}:admin_logentry_{name}", args=args)).content.decode()

    def assertWords(self, body, count):
        self.assertEqual(body.count(READ), count)
        for markup in ("&lt;div", "&lt;strong", "<img", "onerror"):
            self.assertNotIn(markup, body)

    def test_the_record_page_and_its_rail_show_the_words(self):
        self.assertWords(self.read("rich_text_test", self.user), count=2)  # the field and the rail's details

    def test_a_view_only_person_reads_the_words_too(self):
        user_model = get_user_model()
        name = "reader@example.com" if "email" in user_model.USERNAME_FIELD else "reader"
        reader = user_model.objects.create(**{user_model.USERNAME_FIELD: name, "is_staff": True})
        reader.user_permissions.add(Permission.objects.get(content_type__app_label="admin", codename="view_logentry"))
        self.assertWords(self.read("rich_text_test", reader), count=2)  # read-only fields (admin/safe_url_readonly.py)

    def test_a_record_pages_inline_rows_and_related_table_show_the_words(self):
        self.client.force_login(self.user)
        body = self.client.get(reverse("rich_text_test:auth_user_change", args=[self.user.pk])).content.decode()
        self.assertEqual(body.count(READ), 1)  # the inline's row, read
        self.assertIn(">Hi there\n&lt;b&gt; second<", body)  # the related table's cell
        for markup in ("&lt;div", "<img", "onerror"):
            self.assertNotIn(markup, body)

    def test_a_list_cell_shows_the_words(self):
        body = self.read("rich_text_test", self.user, name="changelist")
        self.assertIn("Hi there\n&lt;b&gt; second", body)
        for markup in ("&lt;div", "<img", "onerror"):
            self.assertNotIn(markup, body)

    def test_a_field_without_the_editor_shows_what_it_stores(self):
        self.assertIn("&lt;div&gt;Hi &lt;strong&gt;there", self.read("plain_text_test", self.user))


class PlainTextTests(SimpleTestCase):
    def test_a_block_per_line_or_all_on_one(self):
        stored = "<h1>Title</h1><div>One&nbsp;<em>two</em><br>three</div><ul><li>a &amp; b</li><li>c</li></ul>"
        self.assertEqual(plain_text(stored, lines=True), "Title\nOne two\nthree\na & b\nc")
        self.assertEqual(plain_text(stored), "Title One two three a & b c")

    def test_text_stored_before_the_editor_keeps_its_lines(self):
        self.assertEqual(plain_text("first line\n\nsecond <line>", lines=True), "first line\nsecond")

    def test_which_fields_an_admin_shows_as_rich_text(self):
        field, other = LogEntry._meta.get_field("change_message"), LogEntry._meta.get_field("object_repr")
        instance_override = type("Overridden", (SuperAppModelAdmin,), {
            "formfield_overrides": {models.TextField: {"widget": RichTextWidget()}},
        })  # fmt: skip
        for admin, shown in ((RichTextReadAdmin, True), (EveryTextFieldRichAdmin, True), (instance_override, True),
                             (SuperAppModelAdmin, False)):  # fmt: skip
            with self.subTest(admin.__name__):
                self.assertIs(shows_rich_text(admin(LogEntry, SITE), field), shown)
                self.assertFalse(shows_rich_text(admin(LogEntry, SITE), other))

