import json
from pathlib import Path

from django.test import SimpleTestCase

from ..utils import vendor

ROOT = Path(vendor.__file__).resolve().parent.parent  # the component's folder
# Alpine's CSP build has no licence file on npm: frontend/build.sh ships frontend/alpinejs-LICENSE.md.
ALPINE_LICENCE = "static/admin_portal/theme/vendor/alpine-LICENSE.md"


def _is_licence(path: str) -> bool:
    """A licence file: LICENSE, or Font Awesome 4.7's README, the only file of its package that states its licence."""
    name = Path(path).name
    return "LICENSE" in name or name == "README.md"


class VendorTests(SimpleTestCase):
    def test_every_vendored_file_has_its_recorded_bytes(self):
        self.assertEqual(vendor.check(vendor.load()), [])

    def test_every_entry_names_its_package_version_licence_and_source(self):
        for entry in vendor.load()["files"]:
            with self.subTest(path=entry["path"]):
                self.assertTrue(entry["version"][0].isdigit())  # an exact version
                self.assertTrue(entry["license"])
                self.assertTrue(entry["source"].startswith("https://registry.npmjs.org/"))
                self.assertEqual(len(entry["sha256"]), 64)

    def test_every_third_party_file_is_listed(self):
        listed = {entry["path"] for entry in vendor.load()["files"]}
        static = ROOT / "static" / "admin_portal"
        third_party = [*static.rglob("vendor/**/*.js"), *static.rglob("vendor/**/*.css"), *static.rglob("*.woff2")]
        third_party += [*static.rglob("*LICENSE*"), *static.rglob("vendor/**/README.md"), static / "js" / "apex.min.js"]
        found = {p.relative_to(ROOT).as_posix() for p in third_party if p.is_file()} - {ALPINE_LICENCE}
        self.assertEqual(sorted(found), sorted(listed))

    def test_every_package_ships_its_licence(self):
        entries = vendor.load()["files"]
        licensed = {entry["package"] for entry in entries if _is_licence(entry["path"])}
        self.assertEqual({entry["package"] for entry in entries} - licensed, {"@alpinejs/csp"})
        self.assertTrue((ROOT / ALPINE_LICENCE).is_file())

    def test_the_theme_build_copies_the_same_versions(self):
        package = json.loads((ROOT / "frontend" / "package.json").read_text())["devDependencies"]
        for entry in vendor.load()["files"]:
            if entry["package"] in package:
                with self.subTest(package=entry["package"]):
                    self.assertEqual(package[entry["package"]], entry["version"])
