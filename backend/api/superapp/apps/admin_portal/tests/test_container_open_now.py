"""Two container rules (containers.js, checked in the built ui.js; radiocrestin.ro, for upstream): a link marked
data-ui-open-now opens its container as the page loads and its address param leaves the address; a drawer opened
from inside the dialog takes the dialog's place (a review's "Change details")."""

import re
from pathlib import Path

from django.test import SimpleTestCase

THEME = Path(__file__).resolve().parents[1] / "static" / "admin_portal" / "theme"


class ContainerOpenNowScriptTests(SimpleTestCase):
    def setUp(self):
        self.js = (THEME / "ui.js").read_text(encoding="utf-8")

    def test_a_link_marked_open_now_opens_as_the_page_loads_and_leaves_the_address(self):
        match = re.search(r'document\.querySelector\("\[data-ui-open-now\]"\);(.*?)\.click\(\)', self.js)
        self.assertIsNotNone(match, "no data-ui-open-now in ui.js")
        body = match.group(1)
        self.assertRegex(body, r"searchParams\.delete\(\w+\.dataset\.uiOpenNow\)")
        self.assertIn("window.history.replaceState(", body)

    def test_a_drawer_opened_from_the_dialog_closes_the_dialog(self):
        self.assertRegex(self.js, r'if\(\w+==="drawer"\)\{[^}]*\.open&&\w+\.opener&&\w+\.slot\.contains\(\w+\.opener\)'
                                  r'&&\w+\.close\(\{refocus:!1\}\)')
