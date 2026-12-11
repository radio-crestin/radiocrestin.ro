import json
from pathlib import Path

from django.test import SimpleTestCase

from ..utils import vendor

ROOT = Path(vendor.__file__).resolve().parent.parent  # the component's folder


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
        third_party += [static / "js" / "apex.min.js"]
        self.assertEqual(sorted(str(p.relative_to(ROOT)) for p in third_party if p.is_file()), sorted(listed))

    def test_the_theme_build_copies_the_same_versions(self):
        package = json.loads((ROOT / "frontend" / "package.json").read_text())["devDependencies"]
        for entry in vendor.load()["files"]:
            if entry["package"] in package:
                with self.subTest(package=entry["package"]):
                    self.assertEqual(package[entry["package"]], entry["version"])
