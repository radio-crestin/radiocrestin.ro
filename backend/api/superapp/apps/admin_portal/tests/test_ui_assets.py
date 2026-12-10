"""The admin theme's built files (static/admin_portal/theme/) are there and were built from the current sources.

frontend/dist.sh writes SOURCES: the SHA-256 over every file under frontend/, templates/ and template_overrides/ (their
SHA-256, by path) and the django-unfold pin. A change to one of them without running frontend/dist.sh fails here.
A copy without frontend/ has nothing to compare: the test skips.
"""

import hashlib
import re
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parent.parent
THEME = ROOT / "static" / "admin_portal" / "theme"
SKIPPED_NAMES = {"unfold-source.css", "sources.generated.css", ".DS_Store"}
SKIPPED_DIRS = {"node_modules", ".work", "__pycache__"}


def _sources_digest() -> str:
    files = []
    for folder in ("frontend", "templates", "template_overrides"):
        for path in (ROOT / folder).rglob("*"):
            relative = path.relative_to(ROOT)
            if not path.is_file() or SKIPPED_DIRS & set(relative.parts) or path.name in SKIPPED_NAMES:
                continue
            if path.suffix == ".pyc":
                continue
            files.append(relative.as_posix())
    lines = [
        f"{hashlib.sha256((ROOT / name).read_bytes()).hexdigest()}  {name}\n" for name in sorted(files, key=str.encode)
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
