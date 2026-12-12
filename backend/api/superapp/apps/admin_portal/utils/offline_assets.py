"""Every page loads its scripts, stylesheets, fonts and images from the project's own static files.

A project runs without internet access, and its Content Security Policy names no other host, so no template may
load anything from another host and no stylesheet may point at one. external_assets() looks through the templates
and static stylesheets of every installed app (and TEMPLATES' DIRS, every theme's templates, STATICFILES_DIRS) for:

- an element that loads what it names: <script src>, <link href> (a stylesheet, an icon, a preload, a preconnect),
  <img>/<source>/<video>/<audio>/<iframe>/<embed>/<object>/<input type=image> with an http(s):// or // address;
- url(http(s)://…) or @import of such an address, in a template or a .css file.

Links people click (<a href>) and <link rel="canonical"/"alternate"> load nothing and stay allowed. A third-party
file goes into the app's static folder at an exact version (vendor.json, utils/vendor.py) and is loaded with {% static %}.
admin_portal.E003 reports each finding; tests/test_offline_assets.py runs the same search.
"""

from __future__ import annotations

import re
from pathlib import Path

from django.apps import apps
from django.conf import settings

# Elements that fetch what an attribute names, and those attributes.
_ELEMENT = re.compile(
    r"<(script|link|img|source|video|audio|iframe|embed|object|input|track|image|use)\b([^>]*)>", re.IGNORECASE
)
_ATTRIBUTE = re.compile(
    r"\b(src|href|srcset|data|poster|xlink:href)\s*=\s*([\"']?)\s*((?:https?:)?//[^\s\"'>]+)", re.IGNORECASE
)
_REL = re.compile(r"\brel\s*=\s*[\"']?([^\"'>]+)", re.IGNORECASE)
# <link rel> values that load nothing.
_LINK_ONLY = {"canonical", "alternate", "author", "license", "help", "me", "next", "prev", "search", "bookmark"}
_CSS_URL = re.compile(r"(?:url\(\s*[\"']?|@import\s+[\"'])\s*((?:https?:)?//[^\s\"')]+)", re.IGNORECASE)
_TEMPLATE_SUFFIXES = {".html", ".htm", ".svg", ".txt"}


def _line(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def template_findings(text: str) -> list[tuple[int, str]]:
    """(line, address) of everything a template loads from another host."""
    found = []
    for element in _ELEMENT.finditer(text):
        name, attributes = element.group(1).lower(), element.group(2)
        if name == "link":
            rel = _REL.search(attributes)
            if rel and set(rel.group(1).lower().split()) <= _LINK_ONLY:
                continue
        found += [(_line(text, element.start()), match.group(3)) for match in _ATTRIBUTE.finditer(attributes)]
    found += [(_line(text, match.start()), match.group(1)) for match in _CSS_URL.finditer(text)]
    return found


def stylesheet_findings(text: str) -> list[tuple[int, str]]:
    """(line, address) of every url() or @import of another host in a stylesheet."""
    return [(_line(text, match.start()), match.group(1)) for match in _CSS_URL.finditer(text)]


def asset_folders() -> tuple[list[Path], list[Path]]:
    """(template folders, static folders) of every installed app, plus TEMPLATES' DIRS, every built-in theme's
    template folders (themes/loaders.py: not only the active theme's), the active theme's (another mini app's) and
    STATICFILES_DIRS."""
    from ..themes import active, loaders  # noqa: PLC0415 - the template system, once the apps are ready

    templates, statics = [], []
    for config in apps.get_app_configs():
        templates.append(Path(config.path) / "templates")
        statics.append(Path(config.path) / "static")
    for engine in settings.TEMPLATES:
        templates += [Path(folder) for folder in engine.get("DIRS", [])]
    templates += sorted(folder for kind in loaders.KINDS for folder in loaders.ROOT.glob(f"*/{kind}"))
    templates += [folder for folder in loaders.folders(active()) if folder not in templates]
    for entry in getattr(settings, "STATICFILES_DIRS", []):
        statics.append(Path(entry[1] if isinstance(entry, list | tuple) else entry))
    return [f for f in templates if f.is_dir()], [f for f in statics if f.is_dir()]


def external_assets() -> list[tuple[Path, int, str]]:
    """(file, line, address) of everything a page would load from another host."""
    found = []
    templates, statics = asset_folders()
    seen = set()
    for folder in templates:
        for path in sorted(folder.rglob("*")):
            if path.suffix.lower() in _TEMPLATE_SUFFIXES and path.is_file() and path not in seen:
                seen.add(path)
                text = path.read_text(errors="replace")
                found += [(path, line, address) for line, address in template_findings(text)]
    for folder in statics:
        for path in sorted(folder.rglob("*.css")):
            if path.is_file() and path not in seen:
                seen.add(path)
                text = path.read_text(errors="replace")
                found += [(path, line, address) for line, address in stylesheet_findings(text)]
    return found
