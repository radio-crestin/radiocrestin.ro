"""The phone's bottom bar (ui/record_actions.py HeaderActions, ui/record/phone_bar.html): a disabled action never
leads; the next one that can be done does, and the disabled one goes into "…" with its reason (radiocrestin.ro, for
upstream)."""

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from ..ui.record_actions import HeaderActions, MenuSection, ObjectAction

SCRAPE = ObjectAction("Scrape now", "/scrape/", disabled_reason="The station is disabled.")
PLAY = ObjectAction("Open player", "/play/")
EMAIL = ObjectAction("Update email", "/email/")
HISTORY = MenuSection("Actions", [ObjectAction("History", "/history/", group="Actions")])


class PhoneBarTests(SimpleTestCase):
    def test_the_first_action_that_can_be_done_leads(self):
        header = HeaderActions([SCRAPE, PLAY, EMAIL], [HISTORY])
        self.assertIs(header.phone_primary, PLAY)
        self.assertEqual([action.label for action in header.phone_menu[0].actions], ["Scrape now", "Update email"])
        self.assertIs(header.phone_menu[1], HISTORY)

    def test_an_available_first_action_leads_as_before(self):
        header = HeaderActions([PLAY, SCRAPE], [])
        self.assertIs(header.phone_primary, PLAY)
        self.assertEqual(header.phone_menu, [MenuSection(None, [SCRAPE])])

    def test_none_that_can_be_done_leaves_only_the_menu_in_the_bar(self):
        header = HeaderActions([SCRAPE], [HISTORY])
        self.assertIsNone(header.phone_primary)
        self.assertEqual(header.phone_menu, [MenuSection(None, [SCRAPE]), HISTORY])
        html = render_to_string("ui/record/phone_bar.html", {"header": header})
        self.assertIn('class="el-phone-bar"', html)
        self.assertNotIn("el-phone-primary", html)
        self.assertIn("The station is disabled.", html)  # its reason, in "…"

    def test_the_bar_leads_with_the_available_one_and_says_why_in_the_menu(self):
        html = render_to_string("ui/record/phone_bar.html", {"header": HeaderActions([SCRAPE, PLAY], [])})
        lead = html.split("el-phone-primary", 1)[1].split("</a>", 1)[0]
        self.assertIn("Open player", lead)
        self.assertIn("The station is disabled.", html.split("el-phone-primary", 1)[1])
