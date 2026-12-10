"""The theme's checks against the installed Unfold (ui/lint/): an Unfold upgrade that changes a template the theme
overrides, a class or icon the theme's stylesheet lacks, fails here."""

from django.test import SimpleTestCase

from ..ui.lint import css_coverage, material_names, unfold_glyphs, unfold_pins


class UnfoldLintTests(SimpleTestCase):
    def test_overrides_match_the_pinned_unfold_files(self):
        self.assertEqual(unfold_pins.problems(), [])

    def test_the_stylesheet_has_every_class_of_unfolds(self):
        self.assertEqual(css_coverage.problems(), [])

    def test_unfolds_css_icons_are_drawn_without_the_font(self):
        self.assertEqual(unfold_glyphs.problems(), [])

    def test_every_icon_name_in_the_templates_has_an_svg(self):
        self.assertEqual(material_names.problems(), [])
