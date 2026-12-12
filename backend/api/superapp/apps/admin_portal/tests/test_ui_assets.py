"""The admin theme's built files (static/admin_portal/theme/) are there and were built from the current sources.

frontend/dist.sh writes SOURCES: the SHA-256 over every file under frontend/ and under each theme's templates/,
template_overrides/, css/ and js/ (themes/base/ and themes/<name>/), every theme's stylesheet (themes/**/*.css), their
SHA-256 by path, and the django-unfold pin. A change to one of them without running frontend/dist.sh fails here.
A copy without frontend/ has nothing to compare: the test skips.
"""

import hashlib
import re
from fnmatch import fnmatch
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parent.parent
THEME = ROOT / "static" / "admin_portal" / "theme"
SKIPPED_NAMES = {"unfold-source.css", "sources.generated.css", ".DS_Store"}
SKIPPED_DIRS = {"node_modules", ".work"}
# dist.sh's `find themes` patterns (a * also crosses folders, as in find's -path).
THEME_SOURCES = ("themes/*/templates/*", "themes/*/template_overrides/*", "themes/*/css/*", "themes/*/js/*", "*.css")


def _source_files() -> list[str]:
    files = []
    for path in (ROOT / "frontend").rglob("*"):
        relative = path.relative_to(ROOT)
        if path.is_file() and not SKIPPED_DIRS & set(relative.parts) and path.name not in SKIPPED_NAMES:
            if not fnmatch(path.name, "themes.generated.*"):
                files.append(relative.as_posix())
    for path in (ROOT / "themes").rglob("*"):
        relative = path.relative_to(ROOT).as_posix()
        if path.is_file() and path.name != ".DS_Store" and any(fnmatch(relative, p) for p in THEME_SOURCES):
            files.append(relative)
    return files


def _sources_digest() -> str:
    lines = [
        f"{hashlib.sha256((ROOT / name).read_bytes()).hexdigest()}  {name}\n"
        for name in sorted(_source_files(), key=str.encode)
    ]
    pin = re.search(r"^django-unfold==(\S+)", (ROOT / "requirements.txt").read_text(), re.M)
    lines.append(f"django-unfold=={pin.group(1)}\n")
    return hashlib.sha256("".join(lines).encode()).hexdigest()


class BuiltFilesTests(SimpleTestCase):
    def test_the_built_files_are_there(self):
        for name in ("ui.css", "ui.js", "boot.js", "vendor/htmx.min.js", "vendor/alpine.min.js", "SOURCES"):
            with self.subTest(name):
                self.assertGreater((THEME / name).stat().st_size, 0)

    def test_no_eval_in_the_alpine_build(self):
        # Alpine's CSP build: no new Function(), no eval.
        self.assertNotIn("new Function", (THEME / "vendor" / "alpine.min.js").read_text())

    @skipUnless((ROOT / "frontend" / "package.json").exists(), "the component's frontend/ is not here")
    def test_the_build_is_current(self):
        self.assertEqual(
            (THEME / "SOURCES").read_text().strip(),
            _sources_digest(),
            "static/admin_portal/theme/ is older than its sources: run frontend/dist.sh and commit the result.",
        )
