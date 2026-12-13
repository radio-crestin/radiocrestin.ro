"""Escape in Django's autocomplete (select2) inside a drawer or dialog (containers.js, checked in the built ui.js): the
first closes its list, the next closes the container. A multiple select's search field stops its keys from reaching
the page, so the container listens before select2 does. radiocrestin.ro, for upstream."""

import re
from pathlib import Path

from django.test import SimpleTestCase

THEME = Path(__file__).resolve().parents[1] / "static" / "admin_portal" / "theme"


class Select2EscapeScriptTests(SimpleTestCase):
    def setUp(self):
        self.js = (THEME / "ui.js").read_text(encoding="utf-8")

    def handler(self):
        """The capture-phase keydown listener that knows select2."""
        for name in re.findall(r'addEventListener\("keydown",([\w$]+),!0\)', self.js):
            match = re.search(rf"function {re.escape(name)}\(\w+\)\{{(.*?)\}}function ", self.js)
            if match and "select2-container" in match.group(1):
                return match.group(1)
        self.fail("no capture-phase keydown listener for select2 in ui.js")

    def test_escape_in_a_closed_select2_closes_the_container(self):
        body = self.handler()
        self.assertIn('key!=="Escape"', body)
        self.assertIn('closest?.(".select2-container")', body)
        self.assertRegex(body, r"\.panel\.contains\(\w+\)")  # only a select2 in the top container
        self.assertRegex(body, r"\.preventDefault\(\),\w+\.dismiss\(\)")

    def test_escape_in_an_open_select2_only_closes_its_list(self):
        body = self.handler()
        self.assertRegex(body, r'classList\.contains\("select2-container--open"\)\)return')
