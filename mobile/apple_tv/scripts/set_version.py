#!/usr/bin/env python3
"""Gives the Apple TV app the version in pubspec.yaml and the next build number.

`make deploy-apple-tv` runs it. The TV app counts its own builds: App Store
Connect wants each uploaded one higher than the last, on each platform apart.
The numbers live in project.yml and in the two Info.plist files xcodegen
writes from it, so all three change together.

Usage: set_version.py [--keep-build]   (--keep-build: only the version)
"""
import pathlib
import re
import sys

APPLE_TV = pathlib.Path(__file__).resolve().parent.parent
PLISTS = ["RadioCrestinTV/Info.plist", "RadioCrestinTVTopShelf/Info.plist"]


def replaced(text: str, pattern: str, value: str, name: str) -> str:
    text, count = re.subn(pattern, lambda m: m[1] + value + m[2], text)
    if count != 1:
        sys.exit(f"ERROR: expected one {pattern!r} in {name}, found {count}")
    return text


def main() -> None:
    pubspec = (APPLE_TV.parent / "pubspec.yaml").read_text()
    version = re.search(r"^version:\s*([\d.]+)", pubspec, re.M)[1]
    project = APPLE_TV / "project.yml"
    spec = project.read_text()
    build = int(re.search(r'&tvBuild "(\d+)"', spec)[1])
    if "--keep-build" not in sys.argv[1:]:
        build += 1

    spec = replaced(spec, r'(&tvVersion ")[^"]*(")', version, project.name)
    spec = replaced(spec, r'(&tvBuild ")[^"]*(")', str(build), project.name)
    project.write_text(spec)
    for name in PLISTS:
        plist = APPLE_TV / name
        text = plist.read_text()
        for key, value in [
            ("CFBundleShortVersionString", version),
            ("CFBundleVersion", str(build)),
        ]:
            text = replaced(
                text, rf"(<key>{key}</key>\s*<string>)[^<]*(</string>)", value, name
            )
        plist.write_text(text)
    print(f"Apple TV {version} ({build})")


if __name__ == "__main__":
    main()
