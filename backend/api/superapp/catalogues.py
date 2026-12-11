"""The admin's Romanian catalogues (docs/admin-romanian.md): locale/ro/LC_MESSAGES/django.mo and djangojs.mo, built
from their .po files. The .mo files are git-ignored: the image builds them with msgfmt (Dockerfile, `messages` stage);
locally this module does, in plain Python (no GNU gettext needed), whenever a .mo is missing or older than its .po:
for `manage.py runserver` (radio_crestin/apps.py), for the test runner, and for `make compilemessages` without msgfmt:

    python -m superapp.catalogues      # from backend/api

As msgfmt does, it leaves out fuzzy and empty translations. No Django needed.
"""

from __future__ import annotations

import array
import ast
import logging
import os
import struct
import tempfile
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "locale" / "ro" / "LC_MESSAGES"
logger = logging.getLogger(__name__)
DOMAINS = ("django", "djangojs")
MAGIC = 0x950412DE


def pairs() -> list[tuple[Path, Path]]:
    """(.po, .mo) of each domain."""
    return [(FOLDER / f"{domain}.po", FOLDER / f"{domain}.mo") for domain in DOMAINS]


def fresh(po: Path, mo: Path) -> bool:
    return mo.exists() and mo.stat().st_mtime >= po.stat().st_mtime


def build_stale() -> list[Path]:
    """Builds each .mo that is missing or older than its .po; returns those built. A reader never sees half a file:
    each is written beside it, then moved over it."""
    built = []
    for po, mo in pairs():
        if po.exists() and not fresh(po, mo):
            _write_atomically(mo, compiled(po))
            built.append(mo)
    return built


def compiled(po: Path) -> bytes:
    """The .mo bytes of a .po file."""
    messages = {}
    for entry in _entries(po.read_text(encoding="utf-8")):
        strs = entry["msgstr"]
        if "fuzzy" in entry["flags"] and entry["msgid"] or not strs or not all(strs):
            continue
        key = entry["msgid"] if entry["msgid_plural"] is None else entry["msgid"] + "\0" + entry["msgid_plural"]
        if entry["msgctxt"] is not None:
            key = entry["msgctxt"] + "\x04" + key
        messages[key.encode()] = "\0".join(strs).encode()
    return _mo(messages)


def _entries(text: str):
    entry, field = _empty(), None
    for line in [*text.splitlines(), ""]:
        line = line.strip()
        if not line:
            if entry["msgid"] is not None:
                yield entry
            entry, field = _empty(), None
        elif line.startswith("#,"):
            entry["flags"] += line[2:]
        elif line.startswith("#"):
            continue
        elif line.startswith('"'):
            _append(entry, field, _string(line))
        else:
            keyword, _space, rest = line.partition(" ")
            field = keyword
            _append(entry, field, _string(rest), start=True)
    if entry["msgid"] is not None:
        yield entry


def _empty():
    return {"flags": "", "msgctxt": None, "msgid": None, "msgid_plural": None, "msgstr": []}


def _append(entry, field, value, start=False):
    if field.startswith("msgstr"):
        index = int(field[7:-1]) if "[" in field else 0
        while len(entry["msgstr"]) <= index:
            entry["msgstr"].append("")
        entry["msgstr"][index] += value
    else:
        entry[field] = value if start else (entry[field] or "") + value


def _string(quoted: str) -> str:
    """A .po string's value: its C escapes are Python's."""
    return ast.literal_eval(quoted)


def _mo(messages: dict[bytes, bytes]) -> bytes:
    keys = sorted(messages)
    ids = strs = b""
    offsets = []
    for key in keys:
        offsets.append((len(ids), len(key), len(strs), len(messages[key])))
        ids += key + b"\0"
        strs += messages[key] + b"\0"
    keys_start = 7 * 4 + 16 * len(keys)
    values_start = keys_start + len(ids)
    table = []
    for id_offset, id_length, _str_offset, _str_length in offsets:
        table += [id_length, id_offset + keys_start]
    for _id_offset, _id_length, str_offset, str_length in offsets:
        table += [str_length, str_offset + values_start]
    header = struct.pack("<7I", MAGIC, 0, len(keys), 7 * 4, 7 * 4 + len(keys) * 8, 0, 0)
    return header + array.array("I", table).tobytes() + ids + strs


def _write_atomically(path: Path, content: bytes) -> None:
    handle, partial = tempfile.mkstemp(dir=path.parent, suffix=".partial")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(content)
        os.chmod(partial, 0o644)  # as msgfmt leaves it (mkstemp's file is the owner's only)
        os.replace(partial, path)
    finally:
        if os.path.exists(partial):
            os.remove(partial)


if __name__ == "__main__":
    for built in build_stale():
        print(f"Built {built}")
