"""Widgets that draw their own box round an input of theirs, in the theme's forms (themes/base/css/unfold-skin.css):
Django's autocomplete (select2), Unfold's file input, Django's two-box selector. Only the box shows the field's state,
once: what is inside takes none of the theme's input rings, so a focused autocomplete is one ring, not a ring with a
second rounded box round its caret.

Read from the built stylesheet (static/admin_portal/theme/ui.css), so it holds for what ships.
"""

import re

from django.test import SimpleTestCase

from .test_shell_layout import THEME
from .test_themes import css_tokens

FORMS = ":is(.el-add,.el-c-form,.el-erow-input)"
BOX = ":is(.select2.select2-container,div:has(>label>span>input[type=file]))"
FOCUSED_BOX = (":is(.select2.select2-container:is(.select2-container--focus,.select2-container--open),"
               "div:has(>label>span>input[type=file]):focus-within)")  # fmt: skip
INVALID = ":is(.el-add,.el-c-form) .el-field.el-field-bad "
SELECT2 = f"{FORMS} .select2.select2-container--admin-autocomplete"


def bodies(css: str, selector: str) -> list[str]:
    """The bodies of every rule whose selector list holds `selector` (ending with "{": the list ends with it)."""
    return [body for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css) if selector in selectors + "{"]


class WidgetBoxTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.css = (THEME / "ui.css").read_text(encoding="utf-8")

    def test_what_is_inside_a_widget_takes_none_of_the_input_rings(self):
        # Every input rule of a container's form and of an edit card: the ring, its hover, focus and invalid states.
        selectors = re.findall(r"(?:^|})((?::is\(\.el-add,\.el-c-form\) \.el-field|\.el-erow-input) [^{]*)\{", self.css)
        selectors = [s for s in selectors if ":is(input" in s]
        self.assertGreaterEqual(len(selectors), 8)
        for selector in selectors:
            with self.subTest(selector[:90]):
                self.assertIn(".select2-search__field", selector)  # among a multiple's chips, atop a dropdown
                self.assertIn("label>input:has(+span>input[type=file])", selector)  # the file's name
        # Nor base.css's focus halo: the container shows the focus.
        self.assertIn("box-shadow:none", bodies(self.css, ".select2-search__field:focus-visible"))

    def test_select2_and_the_file_box_are_drawn_as_every_input(self):
        idle = "".join(bodies(self.css, f"{FORMS} {BOX}"))
        self.assertIn("background-color:var(--raised);box-shadow:var(--ring)", idle)
        focused = "".join(bodies(self.css, f"{FORMS} {FOCUSED_BOX}"))
        self.assertIn("box-shadow:var(--ring-primary), var(--focus)", focused)
        self.assertIn("outline:none", focused)  # not Unfold's 2 px outline as well
        self.assertIn("box-shadow:var(--ring-danger)", bodies(self.css, INVALID + BOX))
        self.assertIn("box-shadow:var(--ring-danger), var(--focus)", bodies(self.css, INVALID + FOCUSED_BOX))
        self.assertIn("box-shadow:var(--ring-danger)", bodies(self.css, ".el-erow-input [aria-invalid=true]+.select2"))
        disabled = bodies(self.css, f"{FORMS} .select2.select2-container--disabled")
        self.assertIn("background-color:var(--bg-sub)", disabled)

    def test_select2_is_as_tall_as_every_input(self):
        # 32 px, not Unfold's 38: a single's text 10 px in; a multiple's chips the theme's 24 px tags, 4 px apart.
        self.assertIn("min-height:32px!important", bodies(self.css, SELECT2 + "{"))
        single = "".join(bodies(self.css, f"{SELECT2} .select2-selection--single .select2-selection__rendered"))
        self.assertIn("height:30px;padding:5px 32px 5px 10px", single)
        rendered = "".join(bodies(self.css, f"{SELECT2} .select2-selection--multiple .select2-selection__rendered{{"))
        self.assertIn("gap:4px;padding:3px 4px;display:flex", rendered)
        chip = "".join(bodies(self.css, f"{SELECT2} .select2-selection--multiple li.select2-selection__choice{{"))
        self.assertIn("height:24px", chip)
        self.assertIn("background:var(--tag-bg)", chip)
        search = f"{SELECT2} .select2-selection--multiple li.select2-search--inline .select2-search__field"
        self.assertIn("height:24px;margin:0;padding:0 5px", bodies(self.css, search))
        # Unfold's "⋮" beside it on a form page is as tall, so the row is.
        menu = bodies(self.css, ":is(.el-add,.el-c-form) .related-widget-wrapper [x-ref^=relatedWidgetWrapper]")
        self.assertIn("width:32px;height:32px", "".join(menu))
        # A dropdown that opens above keeps the 4 px gap of one below.
        above = bodies(self.css, ".select2-container.select2-container--open .select2-dropdown--above")
        self.assertIn("margin-top:calc(var(--spacing) * -1)", above)

    def test_each_panel_of_the_two_box_selector_shows_its_lists_state(self):
        panels = ".selector :is(.selector-available,.selector-chosen)"
        self.assertIn("box-shadow:none", bodies(self.css, f"{FORMS} .selector select:focus-visible"))
        self.assertIn("border-color:var(--primary);box-shadow:var(--focus)",
                      bodies(self.css, f"{FORMS} {panels}:has(select:focus)"))  # fmt: skip
        self.assertIn("border-color:var(--danger)", bodies(self.css, INVALID + panels))

    def test_the_two_box_selector_is_on_the_themes_tokens(self):
        # Light and dark alike: not Unfold's navy lines and base-900 lists in dark.
        selector = f"{FORMS} .selector"
        panels = bodies(self.css, f"{selector} :is(.selector-available,.selector-chosen){{")
        self.assertIn("border-color:var(--border);background-color:var(--raised)", panels)
        lines = bodies(self.css, f"{selector} :is(h2,.selector-available-title label,.selector-chosen-title label,")
        self.assertEqual(lines, ["border-color:var(--border)"])
        self.assertIn("color:var(--text-body);background-color:#0000", bodies(self.css, f"{selector} select{{"))
        stripes = bodies(self.css, f"{selector} option:nth-child(2n):not(:checked)")
        self.assertIn("background-color:#0000", stripes)  # none
        picked = "".join(bodies(self.css, f"{selector} option:checked"))
        self.assertIn("var(--primary-soft) linear-gradient(var(--primary-soft), var(--primary-soft))", picked)
        self.assertIn("-webkit-text-fill-color:var(--primary-text)", picked)  # a focused list's own colours otherwise

    def test_the_two_box_selector_fits_a_dialog(self):
        # Unfold keeps each panel 240 px wide side by side, more than a 496 px dialog holds: here they share the width.
        panels = bodies(self.css, f"{FORMS} .selector :is(.selector-available,.selector-chosen){{")
        self.assertIn("min-width:0", panels)
        self.assertIn("min-width:0", "".join(bodies(self.css, f"{FORMS} .selector .selector-filter input{{")))

    def test_select2s_dropdown_is_on_the_themes_tokens(self):
        # Attached to <body>: under the theme's root, not a form. Not Unfold's base-900 and navy lines in dark.
        dropdown = "[data-theme] .select2-container.select2-container--open"
        panel = bodies(self.css, f"{dropdown} .select2-dropdown{{")
        self.assertIn("border-color:var(--border);background-color:var(--raised);color:var(--text-body)", panel)
        self.assertIn("border-color:var(--border)", bodies(self.css, f"{dropdown} .select2-search--dropdown{{"))
        highlighted = "".join(bodies(self.css, f"{dropdown} :is(.select2-results__option:hover,"))
        self.assertIn("color:var(--primary-text);background-color:var(--primary-soft)!important", highlighted)

    def test_a_tag_shows_on_its_field_in_dark(self):
        # The theme's tags and an autocomplete's chips: --bg-sub in light, as before; a step above --raised in dark.
        for theme in ("dashboard", "unfold"):
            with self.subTest(theme):
                tokens = css_tokens(theme)
                light = (tokens["light"]["tag-bg"], tokens["light"]["tag-hover"])
                self.assertEqual(light, ("var(--bg-sub)", "var(--border)"))
                self.assertNotIn(tokens["dark"]["tag-bg"], (tokens["dark"]["raised"], tokens["dark"].get("bg-sub")))
                self.assertNotEqual(tokens["dark"]["tag-hover"], tokens["dark"]["tag-bg"])
        self.assertIn("var(--tag-bg)", "".join(bodies(self.css, ".el-tag{")))
        self.assertIn("var(--tag-hover)", "".join(bodies(self.css, ".el-tag-x:hover")))

    def test_a_chips_remove_sign_sits_in_its_middle(self):
        chip = ".select2-selection--multiple li.select2-selection__choice .select2-selection__choice__remove:after"
        self.assertIn("vertical-align:middle", bodies(self.css, chip))
