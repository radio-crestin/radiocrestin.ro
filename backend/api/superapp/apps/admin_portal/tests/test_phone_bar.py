"""The phone's bottom bar (ui/record_actions.py HeaderActions, ui/record/phone_bar.html): a disabled action never
leads; the first one that can be done now does, and the disabled one goes into the menu with its reason; with none
that can be done, the menu alone fills the bar, in words."""

import re

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from ..ui.record_actions import HeaderActions, MenuSection, ObjectAction

SCRAPE = ObjectAction("Scrape now", "/scrape/", disabled_reason="The station is disabled.")
PLAY = ObjectAction("Open player", "/play/")
EMAIL = ObjectAction("Update email", "/email/")
HISTORY = MenuSection("Actions", [ObjectAction("History", "/history/", group="Actions")])


def _bar(header):
    return render_to_string("ui/record/phone_bar.html", {"header": header})


class PhoneBarTests(SimpleTestCase):
    def test_the_first_action_that_can_be_done_leads(self):
        header = HeaderActions([SCRAPE, PLAY, EMAIL], [HISTORY])
        self.assertIs(header.phone_primary, PLAY)
        self.assertEqual(header.phone_menu, [MenuSection(None, [SCRAPE, EMAIL]), HISTORY])  # in their order

    def test_an_available_first_action_leads_as_before(self):
        header = HeaderActions([PLAY, SCRAPE], [])
        self.assertIs(header.phone_primary, PLAY)
        self.assertEqual(header.phone_menu, [MenuSection(None, [SCRAPE])])

    def test_the_lead_comes_first_and_the_disabled_one_says_why_in_the_menu(self):
        html = _bar(HeaderActions([SCRAPE, PLAY], []))
        lead, menu = html.split("el-phone-primary", 1)[1].split('class="el-menu"', 1)
        self.assertIn("Open player", lead)  # first in the bar, so first in the focus order
        self.assertNotIn("Scrape now", lead)
        disabled = re.search(r'<button type="button" role="menuitem" tabindex="-1" class="el-pop-opt" '
                             r'aria-disabled="true">.*?</button>', menu, re.S).group()  # fmt: skip
        self.assertIn("Scrape now", disabled)
        self.assertIn('<span class="el-opt-sub">The station is disabled.</span>', disabled)  # read with its name

    def test_none_that_can_be_done_leaves_the_menu_alone_in_words(self):
        header = HeaderActions([SCRAPE], [HISTORY])
        self.assertIsNone(header.phone_primary)
        self.assertEqual(header.phone_menu, [MenuSection(None, [SCRAPE]), HISTORY])
        html = _bar(header)
        self.assertIn('class="el-phone-bar"', html)  # before: no way to these actions on a phone
        self.assertNotIn("el-phone-primary", html)
        self.assertRegex(html, r'aria-label="More actions">\s*More actions<svg')  # a wide button in words, not "…"
        self.assertIn("The station is disabled.", html)

    def test_no_buttons_no_bar(self):
        self.assertEqual(_bar(HeaderActions([], [HISTORY])).strip(), "")  # the header's "…" stays
