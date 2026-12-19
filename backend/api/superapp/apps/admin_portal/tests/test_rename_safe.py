"""Nothing in the app names its own package, so it keeps working when its folder is renamed: no string and no import
or dotted name in code (package.py builds them). Docstrings and comments may: they show what a host project writes
in its own settings, e.g. `handler404`."""

import os
import tokenize
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase

from ..package import APP

ROOT = Path(__file__).resolve().parents[1]
SKIPPED = {"__pycache__", "node_modules"}


def app_files(root: Path = ROOT) -> list[Path]:
    """The app's Python files: not this repository's example project or screenshot staging, which a host doesn't get
    (copier.yml `_exclude`)."""
    found = []
    for folder, subfolders, files in os.walk(root):
        subfolders[:] = [name for name in subfolders if _walked(Path(folder) / name, root)]
        found += [Path(folder) / name for name in files if name.endswith(".py")]
    return sorted(found)


def _walked(folder: Path, root: Path) -> bool:
    return not folder.name.startswith(".") and folder.name not in SKIPPED and folder not in _not_shipped(root)


def _not_shipped(root: Path) -> tuple[Path, ...]:
    return root / "docs", root / "example"


def hits(path: Path) -> list[tuple[int, str]]:
    """(line, text) of each string, import or dotted name in `path`'s code that names the app's package."""
    with tokenize.open(path) as source:
        lines = source.read().splitlines()
    with tokenize.open(path) as source:
        tokens = [token for token in tokenize.generate_tokens(source.readline) if token.type not in SILENT]
    found = {token.start[0] for token in _strings(tokens) if APP in token.string}
    found |= {line for line, name in _dotted_names(tokens) if name == APP or name.startswith(f"{APP}.")}
    return [(line, lines[line - 1].strip()) for line in sorted(found)]


SILENT = (tokenize.NL, tokenize.COMMENT)
TEXT = (tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", tokenize.STRING))
STATEMENT_START = (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)
STATEMENT_END = (tokenize.NEWLINE, tokenize.ENDMARKER)


def _strings(tokens: list) -> list:
    """The string tokens that aren't a statement of their own (a docstring)."""
    documentation = set()
    for start, token in enumerate(tokens):
        if token.type == tokenize.STRING and (start == 0 or tokens[start - 1].type in STATEMENT_START):
            end = start
            while tokens[end].type == tokenize.STRING:
                end += 1
            if tokens[end].type in STATEMENT_END:
                documentation.update(range(start, end))
    return [token for index, token in enumerate(tokens) if token.type in TEXT and index not in documentation]


def _dotted_names(tokens: list) -> list[tuple[int, str]]:
    """(line, name) of each name in code, `a.b.c` read whole: what an import or an attribute names."""
    names = []
    for start, token in enumerate(tokens):
        if token.type != tokenize.NAME or (start and tokens[start - 1].string == "."):
            continue
        parts, end = [token.string], start + 1
        while end + 1 < len(tokens) and tokens[end].string == "." and tokens[end + 1].type == tokenize.NAME:
            parts.append(tokens[end + 1].string)
            end += 2
        names.append((token.start[0], ".".join(parts)))
    return names


class RenameSafeTests(SimpleTestCase):
    def test_no_file_names_the_apps_package(self):
        found = [f"{path.relative_to(ROOT)}:{line}: {text}" for path in app_files() for line, text in hits(path)]
        if found:
            self.fail("Name the app's own modules relatively (package.py here()):\n" + "\n".join(found))

    def test_every_app_file_is_read_and_the_host_project_is_not(self):
        files = app_files()
        self.assertIn(Path(__file__).resolve(), files)
        self.assertIn(ROOT / "package.py", files)
        self.assertFalse([path for path in files if set(_not_shipped(ROOT)) & set(path.parents)])

    def test_it_sees_strings_imports_and_names_but_not_docstrings_or_comments(self):
        source = (
            f'"""Write handler404 = "{APP}.errors.page_not_found"."""\n'
            f"from {APP}.ui import search  # {APP}\n"
            f"import {APP} . ui . models\n"
            f'PATH = "{APP}.ui.formats"\n'
            f'LOG = f"{{1}}{APP}.errors"\n'
            f"VALIDATOR = {APP}.ui.models.validate_language\n"
            "def view():\n"
            f'    """Docs naming {APP}."""\n'
            "    from .ui import search\n"
            f'    return "{APP}_other"\n'
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(source, encoding="utf-8")
            lines = [line for line, _text in hits(path)]
        self.assertEqual(lines, [2, 3, 4, 5, 6, 10])
