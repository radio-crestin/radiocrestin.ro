"""The themes (themes/): chosen in settings, checked, put on every page, and accent colours that keep WCAG contrast."""

import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core import checks
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .. import themes
from ..themes import colors
from ..themes.checks import check_theme_settings


class ThemeSettingsTests(SimpleTestCase):
    def test_dashboard_is_the_default(self):
        self.assertEqual(themes.DEFAULT, "dashboard")
        self.assertEqual(themes.active().name, "dashboard")
        self.assertEqual(themes.accent(), "#314EF4")

    @override_settings(SUPERAPP_THEME="unfold")
    def test_the_project_picks_its_theme(self):
        self.assertEqual(themes.active().name, "unfold")
        self.assertEqual(themes.accent(), themes.THEMES["unfold"].accent)
        self.assertEqual(check_theme_settings(), [])

    @override_settings(SUPERAPP_THEME="stripe")
    def test_the_former_name_still_means_the_dashboard_theme_and_warns(self):
        self.assertEqual(themes.active().name, "dashboard")
        self.assertEqual(themes.accent(), "#314EF4")
        messages = check_theme_settings()
        self.assertEqual([(message.id, message.level) for message in messages], [("admin_portal.W201", checks.WARNING)])
        self.assertIn(f'SUPERAPP_THEME = "{themes.PATHS["dashboard"]}"', messages[0].hint)

    @override_settings(SUPERAPP_THEME="dashboard")
    def test_the_new_name_needs_no_message(self):
        self.assertEqual(check_theme_settings(), [])

    @override_settings(SUPERAPP_THEME="material", SUPERAPP_THEME_ACCENT="blue")
    def test_unknown_values_fall_back_and_are_reported(self):
        self.assertEqual(themes.active().name, "dashboard")
        self.assertEqual(themes.accent(), "#314EF4")
        self.assertEqual([error.id for error in check_theme_settings()], ["admin_portal.E201", "admin_portal.E202"])

    @override_settings(SUPERAPP_THEME_ACCENT="#0072e9")
    def test_a_brand_colour_brings_its_tokens(self):
        context = themes.context(None)
        self.assertEqual(themes.accent(), "#0072E9")
        self.assertIn("--primary:#0072E9;", context["ui_accent_css"])
        self.assertIn(":root[data-theme][data-accent].dark", context["ui_accent_css"])

    def test_the_themes_own_colour_needs_no_css(self):
        self.assertEqual(themes.context(None)["ui_accent_css"], "")


class AccentContrastTests(SimpleTestCase):
    HUES = [f"#{r:02X}{g:02X}{b:02X}" for r in (0, 96, 200, 255) for g in (0, 128, 230) for b in (0, 120, 255)]

    def colours(self):
        return [value for _name, value in colors.PRESETS] + self.HUES

    def test_accent_text_reads_on_every_surface(self):
        for value in self.colours():
            tokens = colors.accent_tokens(value)
            with self.subTest(value):
                for surface in colors.LIGHT_SURFACES:
                    self.assertGreaterEqual(colors.contrast(tokens["light"]["primary-text"], surface), colors.AA)
                for surface in colors.DARK_SURFACES:
                    self.assertGreaterEqual(colors.contrast(tokens["dark"]["primary-text"], surface), colors.AA)

    def test_the_label_on_an_accent_button_reads(self):
        for value in self.colours():
            tokens = colors.accent_tokens(value)
            with self.subTest(value):
                self.assertGreaterEqual(colors.contrast(tokens["light"]["on-primary"], tokens["light"]["primary"]), colors.AA)

    def test_oklch_round_trip_keeps_the_colour(self):
        for value in self.colours():
            with self.subTest(value):
                self.assertEqual(colors.from_oklch(*colors.to_oklch(value)), value)

    def test_only_hex_colours(self):
        for value in ("#12345", "123456", "#GGGGGG", None, "red"):
            with self.subTest(value), self.assertRaises(ValueError):
                colors.accent_tokens(value)


def css_tokens(theme: str) -> dict[str, dict[str, str]]:
    """The tokens a theme's tokens.css sets, by mode: its first block is light mode, its second dark."""
    css = re.sub(r"/\*.*?\*/", "", (Path(themes.__file__).parent / theme / "tokens.css").read_text(), flags=re.S)
    light, dark = re.findall(r"\{([^}]*)\}", css)[:2]
    return {mode: dict(re.findall(r"--([\w-]+):\s*([^;]+);", block)) for mode, block in (("light", light), ("dark", dark))}


class DashboardTokensTests(SimpleTestCase):
    """The accent colours written in themes/dashboard/tokens.css are the ones themes/colors.py derives from the theme's
    accent, so the default page and a page with SUPERAPP_THEME_ACCENT set to that same colour look the same."""

    def test_the_static_accent_tokens_are_the_derived_ones(self):
        written = css_tokens("dashboard")
        derived = colors.accent_tokens(themes.THEMES["dashboard"].accent)
        for mode in ("light", "dark"):
            for name, value in derived[mode].items():
                with self.subTest(mode=mode, token=name):
                    self.assertEqual(written[mode][name], value)

    def test_the_surfaces_accent_text_is_checked_on_are_the_themes(self):
        written = css_tokens("dashboard")
        self.assertEqual(colors.LIGHT_SURFACES, (written["light"]["bg"], written["light"]["bg-sub"]))
        self.assertEqual(colors.DARK_SURFACES, (written["dark"]["bg"], written["dark"]["bg-sub"]))
        self.assertEqual(colors.DARK_TEXT, written["light"]["text"])

    def test_text_reads_at_aa_on_every_surface(self):
        written = css_tokens("dashboard")
        for mode, surfaces in (("light", ("bg", "bg-sub", "bg-sub2")), ("dark", ("bg", "bg-sub", "bg-sub2", "raised"))):
            tokens = written[mode]
            for text in ("text", "text-body", "text-2", "text-3", "primary-text", "danger-text"):
                for surface in surfaces:
                    with self.subTest(mode=mode, text=text, surface=surface):
                        self.assertGreaterEqual(colors.contrast(tokens[text], tokens[surface]), colors.AA)
            for kind in ("ok", "bad", "warn", "info", "neutral", "brand"):
                with self.subTest(mode=mode, badge=kind):
                    self.assertGreaterEqual(colors.contrast(tokens[f"{kind}-fg"], tokens[f"{kind}-bg"]), colors.AA)

    def test_placeholders_read_at_aa(self):
        written = css_tokens("dashboard")
        for mode in ("light", "dark"):
            for surface in ("bg", "bg-sub", "bg-sub2", "raised"):
                with self.subTest(mode=mode, surface=surface):
                    self.assertGreaterEqual(colors.contrast(written[mode]["placeholder"], written[mode][surface]), colors.AA)

    def test_a_checkbox_edge(self):
        written = css_tokens("dashboard")
        for mode in ("light", "dark"):
            for surface in ("bg", "bg-sub", "bg-sub2", "raised"):
                with self.subTest(mode=mode, surface=surface):
                    self.assertGreaterEqual(colors.contrast(written[mode]["control-edge"], written[mode][surface]), 3)


class ChartSeriesTests(SimpleTestCase):
    """A brand colour's series takes chart-1; a theme series that looks like it takes the theme's own chart-1."""

    def test_each_themes_series_are_those_of_its_tokens(self):
        for name, theme in themes.THEMES.items():
            written = css_tokens(name)
            for index, mode in enumerate(("light", "dark")):
                with self.subTest(theme=name, mode=mode):
                    self.assertEqual(theme.chart_series[index], tuple(written[mode][f"chart-{n}"] for n in range(1, 7)))

    def test_a_series_like_the_brand_colours_takes_the_themes_first(self):
        series = themes.THEMES["dashboard"].chart_series
        css = colors.accent_css("#ED6A04", series)  # an orange, beside the theme's orange chart-3
        light, dark = css.split(".dark")
        self.assertIn("--chart-3:#314EF4;", light)
        self.assertIn("--chart-4:#4C71FB;", dark)  # dark mode lifts it nearest to the red chart-4
        self.assertEqual(colors.series_swap(colors.accent_tokens("#ED6A04")["light"]["chart-1"], series[0]), {"chart-3": "#314EF4"})

    def test_nothing_swaps_when_no_series_is_close(self):
        series = themes.THEMES["dashboard"].chart_series
        css = colors.accent_css("#9333EA", series)  # purple: none of the theme's series looks like it
        self.assertNotRegex(css, r"--chart-[2-6]:")

    def test_nothing_swaps_when_the_themes_first_is_close_too(self):
        # A blue brand colour is near the theme's blue chart-6 and its cobalt chart-1: swapping would only trade one pair.
        self.assertEqual(colors.series_swap("#0072E9", themes.THEMES["dashboard"].chart_series[0]), {})

    @override_settings(SUPERAPP_THEME_ACCENT="#ED6A04")
    def test_the_page_gets_the_swap(self):
        self.assertIn("--chart-3:#314EF4;", themes.context(None)["ui_accent_css"])


class ThemeOnThePageTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser("theme@example.com", "theme@example.com", "pw-theme-only")
        self.client.force_login(user)

    def page(self):
        return self.client.get(reverse("admin:index")).content.decode()

    def test_the_default_theme_is_on_the_page_without_web_fonts(self):
        html = self.page()
        self.assertIn('data-theme="dashboard"', html)
        self.assertNotIn("data-accent", html)
        self.assertNotIn('rel="preload"', html)

    @override_settings(SUPERAPP_THEME="unfold", SUPERAPP_THEME_ACCENT="#0072E9")
    def test_the_projects_theme_fonts_and_colour(self):
        html = self.page()
        self.assertIn('data-theme="unfold"', html)
        self.assertIn(" data-accent ", html)
        self.assertIn("Inter-Regular.woff2", html)
        self.assertIn("--primary:#0072E9;", html)
        self.assertIn("--ring-primary:0 0 0 1px #0072E9,", html)

    def test_apexcharts_never_holds_up_the_first_paint(self):
        self.assertRegex(self.page(), r'<script src="[^"]*admin_portal/js/apex\.min\.js" defer></script>')
