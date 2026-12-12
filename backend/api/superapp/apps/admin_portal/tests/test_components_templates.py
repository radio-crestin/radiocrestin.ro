"""The base components (themes/base/templates/ui/components/): badges in sentence case with their tones, banner tones by
their design-system names, and the small elements (avatar, spinner, task list, accordion, setup banner, empty state)."""

from django.template import Context, Template
from django.template.loader import render_to_string
from django.test import SimpleTestCase

from ..templatetags.ui_components import initials


def render(component, **context):
    return render_to_string(f"ui/components/{component}.html", context)


class BadgeTests(SimpleTestCase):
    def test_tones_by_their_design_system_names(self):
        html = Template('{% load ui %}{% pill "positive" "Paid" %}{% pill "urgent" "Action required" %}').render(Context())
        self.assertIn('class="el-pill el-p-ok"', html)
        self.assertIn('class="el-pill el-p-urgent"', html)
        self.assertIn(">Action required<", html)

    def test_badge_with_a_trailing_icon(self):
        html = render("badge", tone="negative", text="Failed", icon="x")
        self.assertIn("el-p-bad", html)
        self.assertLess(html.index("Failed"), html.index("<svg"))


class BannerTests(SimpleTestCase):
    def test_caution_and_critical_are_warn_and_bad(self):
        self.assertIn("el-note el-warn", render("callout", tone="caution", text="Check"))
        self.assertIn("el-note el-bad", render("callout", tone="critical", text="Broken"))
        self.assertIn('class="el-note"', render("callout", tone="default", text="Note"))

    def test_dismissible_banner_starts_without_its_button(self):
        html = render("callout", text="New prices", dismiss=1)
        self.assertIn('x-show="!gone"', html)
        self.assertIn('class="el-note-x" hidden', html)

    def test_setup_banner(self):
        html = render("setup_banner", title="3 steps remaining", next_label="Add a bank", next_href="/bank/", all_href="/guide/")
        self.assertIn('href="/bank/"', html)
        self.assertIn('href="/guide/"', html)


class ElementTests(SimpleTestCase):
    def test_initials(self):
        self.assertEqual(initials("Jane van Diaz"), "JD")
        self.assertEqual(initials("jane.diaz@example.com"), "JD")
        self.assertEqual(initials("acme"), "A")
        self.assertEqual(initials(""), "")

    def test_avatar(self):
        self.assertIn(">JD<", render("avatar", name="Jane Diaz"))
        self.assertIn("is-sm is-account", render("avatar", name="Acme", size=24, account=1))

    def test_spinner_sizes_and_words(self):
        self.assertIn("el-spin is-lg", render("spinner", size="lg"))
        self.assertIn('role="status"', render("spinner"))

    def test_task_list_says_each_status(self):
        tasks = [{"title": "Verify", "status": "done"}, {"title": "Bank", "status": "doing", "children": [{"title": "Confirm"}]}]
        html = render("task_list", tasks=tasks)
        self.assertIn("is-done", html)
        self.assertIn("Complete:", html)
        self.assertIn("In progress:", html)
        self.assertIn("Not started:", html)
        self.assertEqual(html.count('<ul class="el-tasks">'), 2)

    def test_accordion(self):
        html = render("accordion", items=[{"title": "When?", "text": "Daily", "open": True}, {"title": "Who?", "text": "All"}])
        self.assertEqual(html.count("<details"), 2)
        self.assertIn("<details class=\"el-acc-item\" open>", html)

    def test_empty_state_kinds(self):
        page = render("empty_state", title="No customers yet.", learn_more="/docs/")
        self.assertIn("el-empty-ic", page)
        self.assertIn('href="/docs/"', page)
        section = render("empty_state", title="No payouts yet.", section=1)
        self.assertIn("el-empty is-section", section)
        self.assertNotIn("el-empty-ic", section)


class ToastTests(SimpleTestCase):
    """Toasts as Stripe's .Toast (themes/base/css/components/toasts.css, DESIGN_SYSTEM.md §13): its gray-700, a
    white tick in a circle, no ×: a toast leaves by itself."""

    def test_a_toast_that_leaves_by_itself_has_no_close_button(self):
        from django.contrib.messages import constants
        from django.contrib.messages.storage.base import Message

        for html in (render("toast", text="Saved"), render("toast", message=Message(constants.SUCCESS, "Saved"))):
            self.assertIn("Saved", html)
            self.assertNotIn("el-toast-x", html)
            self.assertIn('class="el-toast"', html)

    def test_the_built_toast_is_stripes(self):
        from pathlib import Path

        css = (Path(__file__).resolve().parent.parent / "static/admin_portal/theme/ui.css").read_text()
        self.assertIn("--toast-bg:#414552", css)
        self.assertIn("--toast-bg:#3f3f46", css)  # the dark theme's: a raised zinc
        self.assertIn("bottom:calc(8px + env(safe-area-inset-bottom,0px))", css)
        self.assertIn("@keyframes el-toast-in{0%{opacity:0}to{opacity:1}}", css)
