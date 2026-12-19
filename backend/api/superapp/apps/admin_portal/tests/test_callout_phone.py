"""A banner on a phone (themes/base/css/components/callout.css): its text keeps the row beside the icon and the
action goes under it, so the text never shrinks to a column of single words."""

from pathlib import Path

from django.test import SimpleTestCase

CSS = Path(__file__).resolve().parent.parent / "static/admin_portal/theme/ui.css"


class CalloutOnAPhoneTests(SimpleTestCase):
    def test_the_action_wraps_under_the_text(self):
        css = CSS.read_text()
        self.assertIn(".el-note{flex-wrap:wrap}", css)
        self.assertIn(".el-note-action{flex:100%;justify-content:space-between;align-items:center;gap:8px;display:flex}", css)
        self.assertIn(".el-note:has(>svg) .el-note-action{padding-left:28px}", css)
