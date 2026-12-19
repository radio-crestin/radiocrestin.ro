"""Status badges (ui/status.py, DESIGN_SYSTEM.md §9 "Badge"): Stripe's current chip, the word alone by default; an icon
after it only when the admin sets `ui_status_icons` (by tone, or chosen per value)."""

from types import SimpleNamespace

from django.test import SimpleTestCase

from ..ui import status

LABELS = {"succeeded": "success", "failed": "danger", "refunded": "", "pending": "info"}


class StatusBadgeTests(SimpleTestCase):
    def _badge(self, value, icons=False):
        return str(status.badge(SimpleNamespace(ui_status_icons=icons), value, LABELS))

    def test_the_word_alone_by_default(self):
        html = self._badge(("succeeded", "Succeeded"))
        self.assertIn("el-pill el-p-ok", html)
        self.assertIn("Succeeded", html)
        self.assertNotIn("<svg", html)

    def test_an_icon_by_tone_when_asked(self):
        ok = self._badge(("succeeded", "Succeeded"), icons=True)
        self.assertIn("<svg", ok)
        self.assertLess(ok.index("Succeeded"), ok.index("<svg"))  # the icon after the word
        self.assertEqual(status.icon_for(SimpleNamespace(ui_status_icons=True), "failed", "bad"), "x")
        self.assertEqual(status.icon_for(SimpleNamespace(ui_status_icons=True), "refunded", "neutral"), "clock")

    def test_an_icon_per_value(self):
        admin = SimpleNamespace(ui_status_icons={"refunded": "undo", "pending": ""})
        self.assertEqual(status.icon_for(admin, "refunded", "neutral"), "undo")
        self.assertEqual(status.icon_for(admin, "pending", "info"), "")  # none for this one
        self.assertEqual(status.icon_for(admin, "succeeded", "ok"), "check")  # the others by tone
        self.assertNotIn("<svg", str(status.badge(admin, ("pending", "Pending"), LABELS)))

    def test_words_are_escaped(self):
        html = self._badge(("x", "<b>Bold</b>"), icons=True)
        self.assertNotIn("<b>", html)
