"""The icons (ui/icons.py): Lucide's drawings, stroked by the size they are drawn at, every name a template or module
asks for present, and the copies the scripts keep equal to ours."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from django.template import Context, Template
from django.template.loader import render_to_string
from django.test import SimpleTestCase

from ..templatetags.ui import icon_name
from ..ui.icons import MATERIAL, PATHS, stroke_for
from ..ui.material_icons import DEFAULT_SIZE, inline_icons, svg_for

ROOT = Path(__file__).resolve().parents[1]  # the admin_portal component
SVG_NS = "{http://www.w3.org/2000/svg}"
SHAPES = {"path", "circle", "rect", "line", "polyline", "polygon", "ellipse", "g"}
SIZES = (12, 14, 16, 18, 20, 24)


def render(source: str) -> str:
    return Template("{% load ui %}" + source).render(Context({}))


def parse(svg: str) -> ET.Element:
    return ET.fromstring(svg.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1))


class StrokeTests(SimpleTestCase):
    def test_stroke_draws_stripes_weight_per_size(self):
        self.assertEqual(
            {size: stroke_for(size) for size in (12, 16, 20, 24, 32)}, {12: 2.5, 16: 1.875, 20: 1.8, 24: 1.75, 32: 1.75}
        )

    def test_up_to_16_px_the_line_is_one_and_a_quarter_pixels(self):
        for size in (9, 12, 13, 14, 15, 16):
            with self.subTest(size=size):
                self.assertAlmostEqual(stroke_for(size) * size / 24, 1.25, places=2)

    def test_between_the_stops_the_stroke_thins_steadily(self):
        strokes = [stroke_for(size) for size in range(16, 25)]
        self.assertEqual(strokes, sorted(strokes, reverse=True))

    def test_a_size_that_is_no_number_gets_the_16_px_stroke(self):
        for size in ("", "big", None, 0, -4):
            with self.subTest(size=size):
                self.assertEqual(stroke_for(size), 1.875)  # type: ignore[arg-type]


class IconTagTests(SimpleTestCase):
    def test_every_name_renders_a_valid_svg_with_the_stroke_for_its_size(self):
        for name in PATHS:
            for size in SIZES:
                with self.subTest(name=name, size=size):
                    root = parse(render(f'{{% icon "{name}" size={size} %}}'))
                    self.assertEqual(root.tag, f"{SVG_NS}svg")
                    self.assertEqual(root.get("viewBox"), "0 0 24 24")
                    self.assertEqual((root.get("width"), root.get("height")), (str(size), str(size)))
                    self.assertEqual(float(root.get("stroke-width")), stroke_for(size))
                    self.assertEqual(
                        (root.get("fill"), root.get("stroke"), root.get("stroke-linecap"), root.get("stroke-linejoin")),
                        ("none", "currentColor", "round", "round"),
                    )
                    shapes = list(root.iter())[1:]
                    self.assertTrue(shapes, "an icon with nothing in it")
                    self.assertEqual({el.tag.removeprefix(SVG_NS) for el in shapes} - SHAPES, set())

    def test_drawings_carry_no_colour_or_stroke_of_their_own(self):
        for name, body in PATHS.items():
            with self.subTest(name=name):
                self.assertNotRegex(body, r"stroke(?:-width)?=|style=|<script|\son\w+=|href=")
                self.assertEqual(set(re.findall(r'fill="([^"]*)"', body)) - {"currentColor"}, set())

    def test_the_stroke_argument_no_longer_changes_the_weight(self):
        html = render('{% icon "x" size=14 stroke=2.6 %}')
        self.assertIn(f'stroke-width="{stroke_for(14)}"', html)

    def test_the_default_size_is_16(self):
        self.assertIn('width="16" height="16"', render('{% icon "search" %}'))
        self.assertIn('stroke-width="1.875"', render('{% icon "search" %}'))

    def test_a_label_names_the_icon_otherwise_it_is_hidden(self):
        self.assertIn('aria-hidden="true"', render('{% icon "bell" %}'))
        self.assertIn('role="img" aria-label="Alerts"', render('{% icon "bell" label="Alerts" %}'))


class MaterialNameTests(SimpleTestCase):
    def test_every_material_name_resolves_to_one_of_ours(self):
        self.assertEqual({target for target in MATERIAL.values() if target not in PATHS}, set())
        for name in MATERIAL:
            with self.subTest(name=name):
                self.assertIn(icon_name(name), PATHS)

    def test_a_material_name_renders_our_svg(self):
        html = render('{% icon "tune" size=20 %}')
        self.assertIn(PATHS["sliders"], html)
        self.assertIn('stroke-width="1.8"', html)

    def test_unfolds_glyphs_get_the_stroke_for_their_size_class(self):
        for classes, size in (("", DEFAULT_SIZE), (" text-sm", 14), (" md-18", 18), (" text-xl", 20), (" text-2xl", 24)):
            with self.subTest(classes=classes):
                html = inline_icons(f'<span class="material-symbols-outlined{classes}">search</span>')
                self.assertIn(f'stroke-width="{stroke_for(size)}"', html)
                self.assertIn(PATHS["search"], html)

    def test_svg_for_draws_at_unfolds_default_size(self):
        self.assertIn(f'stroke-width="{stroke_for(DEFAULT_SIZE)}"', svg_for("cancel") or "")
        self.assertIn(PATHS["circlex"], svg_for("cancel") or "")


# The names templates and modules ask for: {% icon "x" %}, icon="x" (components, MenuItem, ObjectAction,
# TimelineEntry), "icon": "x" (sidebar items, search results), *_icon = "x" (ui_eyebrow_icon, settings_icon) and
# icons={...: "x"} (choice cards).
USES = (
    re.compile(r"""\{%\s*icon\s+["']([a-z0-9_]+)["']"""),
    re.compile(r"""(?<![-\w])icon\s*=\s*_?\(?["']([a-z0-9_]+)["']"""),
    re.compile(r"""["']icon["']\s*:\s*["']([a-z0-9_]+)["']"""),
    re.compile(r"""\w+_icon\s*=\s*["']([a-z0-9_]+)["']"""),
)
ICON_MAPS = re.compile(r"""icons\s*=\s*\{([^}]*)\}""")
NOT_SCANNED = {".venv", "node_modules", "static", "tests", ".work", ".git", "docs", "example", "__pycache__"}
PLACEHOLDERS = {"name"}  # docstrings write {% icon "name" %}


def _sources() -> list[Path]:
    found = [
        p for p in ROOT.rglob("*")
        if p.suffix in {".py", ".html"} and not NOT_SCANNED & set(p.relative_to(ROOT).parts)
    ]  # fmt: skip
    showcase = ROOT / "example" / "superapp" / "apps" / "showcase"  # the component's own example (not in projects)
    if showcase.is_dir():
        found += [p for p in showcase.rglob("*") if p.suffix in {".py", ".html"} and "__pycache__" not in p.parts]
    return found


def used_names() -> dict[str, Path]:
    names: dict[str, Path] = {}
    for path in _sources():
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern in USES:
            for name in pattern.findall(text):
                names.setdefault(name, path)
        for body in ICON_MAPS.findall(text):
            for name in re.findall(r""":\s*["']([a-z0-9_]+)["']""", body):
                names.setdefault(name, path)
    return {name: path for name, path in names.items() if name not in PLACEHOLDERS}


class UsedNameTests(SimpleTestCase):
    def test_the_scan_finds_the_names_in_use(self):
        self.assertTrue({"search", "gear", "copy", "undo"} <= set(used_names()))

    def test_every_name_in_use_is_one_of_ours_or_a_material_name(self):
        missing = {name: str(path.relative_to(ROOT)) for name, path in used_names().items() if icon_name(name) is None}
        self.assertEqual(missing, {}, "add these to ui/icons.py (PATHS, or MATERIAL for a Material Symbols name)")

    def test_the_email_components_names_are_drawn(self):
        """What django-superapp-email asks for: its sidebar (Material names), its inbox's buttons and notes."""
        sidebar = ("email", "mail", "inbox", "alternate_email", "forum", "contacts")
        inbox = ("paperclip", "reply", "replyall", "forward", "image", "file", "bold", "italic", "send", "edit",
                 "trash", "lock", "alert", "error", "archive", "move_to_inbox", "report", "mark_email_unread", "block",
                 "forward_to_inbox")  # fmt: skip
        older = ("all_inbox", "attach_file", "chevron_left", "drafts", "format_bold", "format_italic", "reply_all",
                 "search_off")  # fmt: skip
        self.assertEqual([name for name in sidebar + inbox + older if icon_name(name) not in PATHS], [])


class CopiesTests(SimpleTestCase):
    def test_the_combo_scripts_icons_are_ours(self):
        script = (ROOT / "themes" / "base" / "js" / "components" / "combo.js").read_text(encoding="utf-8")
        block = script[script.index("const ICON = {") : script.index("};", script.index("const ICON = {"))]
        copies = dict(re.findall(r"^\s+([a-z]+): '([^']*)',$", block, re.M))
        self.assertTrue(copies)
        for name, body in copies.items():
            with self.subTest(name=name):
                self.assertEqual(body, PATHS[name])

    def test_lucides_licence_ships_with_the_drawings(self):
        licence = (ROOT / "ui" / "icons_LICENSE.txt").read_text(encoding="utf-8")
        self.assertIn("ISC License", licence)
        self.assertIn("Lucide Icons and Contributors", licence)
        self.assertIn("Cole Bemis", licence)  # Feather's MIT notice for the icons derived from it


class GalleryTests(SimpleTestCase):
    def test_the_gallery_shows_every_icon_and_the_stroke_per_size(self):
        html = render_to_string(
            "ui/gallery/sections/icons.html",
            {"icons": sorted(PATHS), "icon_sizes": [(s, stroke_for(s), round(stroke_for(s) * s / 24, 2)) for s in (12, 24)]},
        )
        self.assertEqual(html.count("<svg"), len(PATHS) + 2)
        self.assertIn("stroke-width 2.5", html)
