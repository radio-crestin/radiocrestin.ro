"""The page's frame (themes/base/css/components/shell.css, base.css; themes/dashboard/DESIGN_SYSTEM.md §7): a list as
wide as the window, every other page in a capped box, the top bar in the same box, and nothing that opens moves the
page.

Read from the built files (static/admin_portal/theme/), so it holds for what ships.
"""

import re
from pathlib import Path

from django.test import SimpleTestCase

from .test_themes import css_tokens

ROOT = Path(__file__).resolve().parent.parent
THEME = ROOT / "static" / "admin_portal" / "theme"
OVERRIDES = ROOT / "themes" / "base" / "template_overrides"
LAYOUT_TOKENS = ("page-px", "page-max", "record-max", "page-pt", "list-max", "list-pt", "tab-h", "tab-fw", "tab-gap")


def rules(css: str, selector: str) -> list[str]:
    """The bodies of every rule whose selector is exactly `selector`."""
    return re.findall(r"(?:^|[}\s])" + re.escape(selector) + r"\{([^}]*)\}", css)


class PageWidthTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.css = (THEME / "ui.css").read_text(encoding="utf-8")

    def test_a_capped_page_and_the_top_bar_share_one_centred_box(self):
        # Stripe's: a record, the overview or settings is centred beside the sidebar, and the top bar takes the same
        # box, so the search starts at the content's left edge and the buttons end at its right one.
        page = "".join(rules(self.css, ".el-page"))
        self.assertIn("max-width:var(--page-cap)", page)
        self.assertIn("margin:0 auto", page)
        top = "".join(rules(self.css, ".el-top-in"))
        self.assertIn("max-width:var(--page-cap)", top)
        self.assertIn("margin:0 auto", top)
        self.assertIn("var(--page-px)", top)

    def test_a_list_fills_the_window(self):
        listed = rules(self.css, ".el-main-col:has(>.el-main>.el-page>:is(.el-dt-page,.el-skel-toolbar))")
        # (then the same selector under html.el-lists-centred: an app's centred lists, below)
        self.assertEqual(listed, ["--page-cap:var(--list-max);--page-top:var(--list-pt)", "--page-cap:var(--page-max)"])

    def test_the_dashboard_has_stripes_measures(self):
        tokens = css_tokens("dashboard")["light"]
        self.assertEqual(tokens["list-max"], "none")
        self.assertEqual(tokens["page-max"], "1360px")  # a 1280 px content box between 40 px gutters
        self.assertEqual(tokens["record-max"], "1520px")  # a record: 1440 px, its main column and its rail
        self.assertEqual((tokens["page-px"], tokens["list-pt"], tokens["page-pt"]), ("40px", "16px", "24px"))

    def test_a_record_is_a_step_wider_unless_every_page_is_full_width(self):
        # A record page and the skeleton that stands for it while it loads; the person's Full width still wins.
        record = 'html:not([data-page-width=full]) .el-main-col:has(.el-record,.el-skel-record)'
        self.assertEqual(rules(self.css, record), ["--page-cap:var(--record-max,var(--page-max))"])
        self.assertEqual(rules(self.css, "html[data-page-width=full] .el-main-col"), ["--page-cap:var(--list-max)"])
        skeletons = (ROOT / "themes/base/templates/ui/shell/skeletons.html").read_text(encoding="utf-8")
        self.assertIn('<template id="ui-skel-detail"><div class="el-page el-skel-page el-skel-record"', skeletons)
        self.assertEqual(css_tokens("unfold")["light"]["record-max"], css_tokens("unfold")["light"]["page-max"])

    def test_an_app_may_centre_its_peoples_lists_and_full_width_still_wins(self):
        # <html class="el-lists-centred"> (ui/layers.py LISTS_CENTRED): a list and the table skeleton take the box of
        # every other page, never under Full width (the person's choice: every page as wide as a list).
        centred = ('html.el-lists-centred:not([data-page-width=full]) '
                   '.el-main-col:has(>.el-main>.el-page>:is(.el-dt-page,.el-skel-toolbar))')  # fmt: skip
        self.assertEqual(rules(self.css, centred), ["--page-cap:var(--page-max)"])

    def test_both_themes_set_the_layout_tokens(self):
        for theme in ("dashboard", "unfold"):
            with self.subTest(theme):
                self.assertLessEqual(set(LAYOUT_TOKENS), set(css_tokens(theme)["light"]))


class NothingMovesThePageTests(SimpleTestCase):
    """Opening a drawer, a dialog, a menu, the palette or the phone's sidebar leaves the page where it is: not a pixel
    to the side. Switching the rail slides the sidebar's column and the page follows it, then settles."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.css = (THEME / "ui.css").read_text(encoding="utf-8")
        cls.js = (THEME / "ui.js").read_text(encoding="utf-8")

    def test_the_scrollbars_gutter_stays_while_the_page_cannot_scroll(self):
        self.assertIn("scrollbar-gutter:stable", "".join(rules(self.css, "html")))

    def test_the_scroll_lock_pads_only_where_the_gutter_is_gone(self):
        # lockScroll (drawer.js) reads scrollbar-gutter: padding on top of the kept gutter narrowed the page by 15 px.
        self.assertIn("scrollbarGutter", self.js)

    def test_the_sidebar_column_slides_and_the_page_settles_at_its_new_width(self):
        frame = "".join(rules(self.css, ".el-app"))
        self.assertIn("transition:grid-template-columns var(--dur-4) var(--ease-ui)", frame)  # none with reduced motion
        self.assertIn("transition:left var(--dur-4) var(--ease-ui)", "".join(rules(self.css, ".el-rail-handle")))
        # While it slides, a chart still drawn at its old width never makes the window scroll sideways.
        self.assertEqual(rules(self.css, ".el-app.is-resizing>.el-main-col"), ["overflow-x:clip"])
        # Once it settles, what sizes itself from the window (ApexCharts, Chart.js) redraws at the new width.
        self.assertIn('"grid-template-columns"', self.js)
        self.assertIn('new Event("resize")', self.js)


class SidebarEdgeTests(SimpleTestCase):
    """The sidebar ends in a 1 px hairline down its right edge, the window's full height, as Stripe's
    (themes/dashboard/DESIGN_SYSTEM.md §7): an inset shadow, so it takes no width and slides with the column."""

    def test_the_sidebar_ends_in_the_design_systems_hairline(self):
        css = (THEME / "ui.css").read_text(encoding="utf-8")
        self.assertIn("box-shadow:inset -1px 0 0 var(--side-border)", "".join(rules(css, ".el-side")))
        # --border, light and dark: set once on :root, so it takes the dark block's --border in dark mode.
        tokens = css_tokens("dashboard")
        self.assertEqual(tokens["light"]["side-border"], "var(--border)")
        self.assertNotIn("side-border", tokens["dark"])


class PageChangeTests(SimpleTestCase):
    """A boosted page change looks like a page load, only faster: a short fade as Stripe's, no settle wait, and
    closed popovers cost nothing to show (motion.js, anchor.js; themes/dashboard/DESIGN_SYSTEM.md §6 "Page change")."""

    def test_the_page_fades_in_as_stripes(self):
        js = (THEME / "ui.js").read_text(encoding="utf-8")
        self.assertIn('duration:120,easing:"cubic-bezier(0, 0, 0.4, 1)"', js)
        self.assertIn('querySelector(".el-top-in")', js)  # the top bar's row, when the page's box changed

    def test_no_view_transition(self):
        sidebar = (OVERRIDES / "admin" / "nav_sidebar.html").read_text(encoding="utf-8")
        self.assertIn('hx-swap="outerHTML"', sidebar)
        self.assertNotIn("transition:true", sidebar)
        css = (THEME / "ui.css").read_text(encoding="utf-8")
        self.assertNotIn("@view-transition", css)  # a full page load paints as it comes, no cross-fade
        self.assertNotIn("::view-transition", css)

    def test_no_settle_wait(self):
        skeleton = (OVERRIDES / "unfold" / "layouts" / "skeleton.html").read_text(encoding="utf-8")
        self.assertIn('"defaultSettleDelay":0', skeleton)

    def test_closed_popovers_are_not_placed(self):
        # anchor.js wraps Alpine's x-anchor directive as Unfold's plugin registers it (built into ui.js).
        self.assertRegex((THEME / "ui.js").read_text(encoding="utf-8"), r'=="anchor"\?\w+\(')
