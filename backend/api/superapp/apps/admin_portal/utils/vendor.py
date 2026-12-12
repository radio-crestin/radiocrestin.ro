"""Third-party browser files this component serves from its own static folder (vendor.json), never from a CDN.

    python3 utils/vendor.py check     every file in vendor.json exists and has its recorded SHA-256 (tests run this too)
    python3 utils/vendor.py refresh   downloads each package at its pinned version from the npm registry, checks the
                                tarball against the registry's integrity hash, writes the file and records its SHA-256

Only the Python standard library; run it where Python is, or in the pinned image:

    docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/c" -w /c python:3.13.18-slim-trixie python3 utils/vendor.py refresh

An entry's "replace" ([regex, replacement] pairs) edits the file as it is written: Trix's link to a source map
that isn't shipped. Each package's licence file is an entry too, next to the package's files (tests/test_vendor.py
checks every package has one).

To update a package: change its "version" in vendor.json, run refresh, look at the diff, commit both. Pages load
these files with {% static %}: a project runs without internet access and its Content Security Policy names no
other host.
"""

import base64
import hashlib
import io
import json
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent  # the component's folder: vendor.json, static/
MANIFEST = HERE / "vendor.json"
REGISTRY = "https://registry.npmjs.org"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load() -> dict:
    return json.loads(MANIFEST.read_text())


def check(manifest: dict) -> list[str]:
    """What is wrong: a file missing, or one whose bytes are not the recorded ones."""
    problems = []
    for entry in manifest["files"]:
        path = HERE / entry["path"]
        if not path.is_file():
            problems.append(f"{entry['path']}: missing")
        elif sha256(path) != entry["sha256"]:
            problems.append(
                f"{entry['path']}: SHA-256 differs from vendor.json ({entry['package']} {entry['version']})"
            )
    return problems


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - the npm registry, https only
        return response.read()


def _tarball(package: str, version: str, cache: dict) -> tarfile.TarFile:
    key = (package, version)
    if key not in cache:
        meta = json.loads(_fetch(f"{REGISTRY}/{package}/{version}"))
        data = _fetch(meta["dist"]["tarball"])
        algorithm, _, expected = meta["dist"]["integrity"].partition("-")
        if base64.b64encode(hashlib.new(algorithm, data).digest()).decode() != expected:
            raise SystemExit(f"{package}@{version}: the tarball does not match the registry's integrity hash")
        cache[key] = tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")
    return cache[key]


def refresh(manifest: dict) -> None:
    cache: dict = {}
    for entry in manifest["files"]:
        member = _tarball(entry["package"], entry["version"], cache).extractfile(entry["member"])
        if member is None:
            raise SystemExit(f"{entry['package']}@{entry['version']} has no file {entry['member']}")
        data = member.read()
        for pattern, replacement in entry.get("replace", []):
            data = re.sub(pattern.encode(), replacement.encode(), data)
        path = HERE / entry["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        entry["source"] = f"{REGISTRY}/{entry['package']}/-/{entry['package'].split('/')[-1]}-{entry['version']}.tgz"
        entry["sha256"] = sha256(path)
        print(f"{entry['path']}  {entry['package']} {entry['version']}")
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else "check"
    manifest = load()
    if command == "refresh":
        refresh(manifest)
        command = "check"
    if command != "check":
        print(__doc__)
        return 2
    problems = check(load())
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
