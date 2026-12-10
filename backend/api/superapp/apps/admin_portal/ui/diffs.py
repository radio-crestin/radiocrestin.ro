"""The diff view for pages that show changes (a record's history, a config file's revisions, a change waiting for
approval): computed here with difflib, rendered by `templates/ui/components/diff.html`, made interactive by the
theme's script (frontend/js/components/diff.js). README.md "Diff view".

    view = diffs.build([diffs.Change("settings.toml", before, after), ...])
    {% include "ui/components/diff.html" with view=view %}

- A summary ("1 file added, 2 files changed; +A -B lines"; only what happened) and a list that jumps to each
  file; entries that didn't change are left out.
- One card per file: its path, a status pill, line counts; a unified diff (and a side-by-side one) with line
  numbers, + and - markers, tinted rows and the changed words highlighted. Unchanged lines more than 3 away from a
  change are folded ("Show N hidden lines"); a file with many changed lines starts collapsed.
- `kind="fields"`: the texts are JSON objects (a record's fields, a settings object) shown as a table of the keys
  that changed, before and after, with the JSON diff one click away. They count as values, not as files.
- `secret=True`: only whether it changed is shown, never a line of it.
- Bounded work: a file over MAX_FILE_BYTES or MAX_FILE_LINES, or past the page's PAGE_LINE_BUDGET, shows as "too
  large to compare here"; word-level highlighting stops after WORD_DIFF_LINES pairs per file and on lines longer
  than WORD_DIFF_MAX.
- Every text is escaped here, once: hostile file contents stay text. Without JavaScript everything is shown,
  unfolded and expanded.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from itertools import zip_longest
from typing import TYPE_CHECKING, Any, Protocol

from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe
from django.utils.text import slugify
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

if TYPE_CHECKING:
    from collections.abc import Iterable

CONTEXT = 3  # unchanged lines kept around each change
COLLAPSE_OVER = 200  # a changed file with more changed lines starts collapsed
COLLAPSE_NEW_OVER = 40  # a new (or removed) file this long starts collapsed
MAX_FILE_BYTES = 256 * 1024  # before + after
MAX_FILE_LINES = 4000  # before + after
PAGE_LINE_BUDGET = 20000  # lines compared on one page, all files together
WORD_DIFF_MAX = 400  # longer lines are only tinted, not compared word by word
WORD_DIFF_LINES = 400  # changed line pairs compared word by word, per file
CACHE_SIZE = 64  # files' diffs kept by (old hash, new hash)
TOKEN = re.compile(r"\w+|\s+|[^\w\s]")  # words, runs of spaces, single other characters
FILE = "file"
FIELDS = "fields"


class Entry(Protocol):
    """What build() takes: `Change`, or any object with these (and optionally kind, secret, title, note)."""

    @property
    def path(self) -> str: ...
    @property
    def before(self) -> str: ...
    @property
    def after(self) -> str: ...


@dataclass(frozen=True)
class Change:
    """One entry for build(): a file's (or a JSON object's) text before and after."""

    path: str
    before: str
    after: str
    secret: bool = False
    kind: str = FILE  # FIELDS: the texts are JSON objects, shown key by key
    title: str = ""  # shown instead of the path (e.g. "Shipping settings")
    note: str = ""  # one line shown first; the lines then sit in a folded section (e.g. a binary file's size)


@dataclass
class Line:
    kind: str  # "same" | "add" | "del"
    old: int | None
    new: int | None
    html: SafeString
    fold: int | None = None  # the fold (hidden-lines group) this line belongs to

    @property
    def marker(self) -> str:
        return {"add": "+", "del": "−"}.get(self.kind, "")  # minus sign


@dataclass
class Fold:
    """Unchanged lines folded away: "Show N hidden lines"."""

    id: int
    count: int
    kind: str = "fold"


@dataclass
class Pair:
    left: Line | None
    right: Line | None
    fold: int | None = None
    kind: str = "pair"


@dataclass
class FieldChange:
    name: str
    before: str  # plain text: the template escapes it
    after: str
    status: str  # "added" | "removed" | "changed"


@dataclass
class FileView:
    path: str
    anchor: str
    kind: str  # FILE | FIELDS
    status: str  # "added" | "changed" | "removed"
    status_label: str
    added: int
    removed: int
    title: str = ""
    rows: list[Line | Fold] = field(default_factory=list)
    pairs: list[Pair | Fold] = field(default_factory=list)
    one_sided: bool = False  # an added or removed file: no side-by-side, nothing on one side
    collapsed: bool = False
    secret: bool = False
    fields: list[FieldChange] | None = None
    too_large: bool = False  # not compared here (bounded work)
    note: str = ""
    lines_before: int = 0
    lines_after: int = 0

    @property
    def tone(self) -> str:
        """The status pill's tone."""
        return {"added": "ok", "removed": "bad"}.get(self.status, "info")


@dataclass
class DiffView:
    files: list[FileView]

    def _count(self, status: str) -> int:
        return sum(1 for f in self.files if f.kind == FILE and f.status == status)

    @property
    def file_count(self) -> int:
        return sum(1 for f in self.files if f.kind == FILE)

    @property
    def value_count(self) -> int:
        return sum(len(f.fields or ()) for f in self.files if f.kind == FIELDS)

    @property
    def added_lines(self) -> int:
        return sum(f.added for f in self.files)

    @property
    def removed_lines(self) -> int:
        return sum(f.removed for f in self.files)

    @property
    def summary(self) -> str:
        """ "1 file added, 2 files changed, 3 values changed": only what happened."""
        parts = []
        added, changed, removed = self._count("added"), self._count("changed"), self._count("removed")
        if added:
            parts.append(ngettext("%(n)d file added", "%(n)d files added", added) % {"n": added})
        if changed:
            parts.append(ngettext("%(n)d file changed", "%(n)d files changed", changed) % {"n": changed})
        if removed:
            parts.append(ngettext("%(n)d file removed", "%(n)d files removed", removed) % {"n": removed})
        values = self.value_count
        if values:
            parts.append(ngettext("%(n)d value changed", "%(n)d values changed", values) % {"n": values})
        elif any(f.kind == FIELDS for f in self.files):
            parts.append(_("values changed"))
        text = ", ".join(parts) or _("No differences")
        return text[:1].upper() + text[1:]


def _text(line: str) -> SafeString:
    return mark_safe(escape(line))  # noqa: S308 - escaped


def _words(old: str, new: str) -> tuple[SafeString, SafeString]:
    """Both lines, escaped, with the words that differ in <mark>."""
    if len(old) > WORD_DIFF_MAX or len(new) > WORD_DIFF_MAX:
        return _text(old), _text(new)
    a, b = TOKEN.findall(old), TOKEN.findall(new)
    left: list[str] = []
    right: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        old_part, new_part = escape("".join(a[i1:i2])), escape("".join(b[j1:j2]))
        if tag == "equal":
            left.append(old_part)
            right.append(new_part)
            continue
        if old_part:
            left.append(f"<mark>{old_part}</mark>")
        if new_part:
            right.append(f"<mark>{new_part}</mark>")
    return mark_safe("".join(left)), mark_safe("".join(right))  # noqa: S308 - escaped


_CACHE: OrderedDict[tuple[str, str], tuple[list[Line | Fold], list[Pair | Fold]]] = OrderedDict()


def _cached_diff(before: str, after: str) -> tuple[list[Line | Fold], list[Pair | Fold]]:
    """_diff, kept for the files seen last (by their contents' hashes)."""
    key = (hashlib.sha256(before.encode()).hexdigest(), hashlib.sha256(after.encode()).hexdigest())
    if key in _CACHE:
        _CACHE.move_to_end(key)
        return _CACHE[key]
    result = _diff(before, after)
    _CACHE[key] = result
    while len(_CACHE) > CACHE_SIZE:
        _CACHE.popitem(last=False)
    return result


def _diff(before: str, after: str) -> tuple[list[Line | Fold], list[Pair | Fold]]:
    """Unified rows and side-by-side pairs, with far unchanged lines folded (fold ids are this file's own).
    difflib with its "junk" heuristic on: very repetitive files stay fast."""
    a, b = before.splitlines(), after.splitlines()
    folds = 0
    worded = 0
    opcodes = difflib.SequenceMatcher(None, a, b).get_opcodes()
    rows: list[Line | Fold] = []
    pairs: list[Pair | Fold] = []
    for index, (tag, i1, i2, j1, j2) in enumerate(opcodes):
        if tag == "equal":
            size = i2 - i1
            head = 0 if index == 0 else CONTEXT
            tail = 0 if index == len(opcodes) - 1 else CONTEXT
            hidden = range(head, size - tail) if size - head - tail > 1 else range(0)
            fold_id = None
            for k in range(size):
                if hidden and k == hidden.start:
                    fold_id = folds
                    folds += 1
                    rows.append(Fold(fold_id, len(hidden)))
                    pairs.append(Fold(fold_id, len(hidden)))
                in_fold = fold_id if k in hidden else None
                line = Line("same", i1 + k + 1, j1 + k + 1, _text(a[i1 + k]), in_fold)
                rows.append(line)
                pairs.append(Pair(line, line, in_fold))
            continue
        deleted: list[Line] = []
        inserted: list[Line] = []
        for k, (old, new) in enumerate(zip_longest(a[i1:i2], b[j1:j2])):
            if old is not None and new is not None and worded < WORD_DIFF_LINES:
                worded += 1
                old_html, new_html = _words(old, new)
            else:
                old_html = _text(old) if old is not None else mark_safe("")
                new_html = _text(new) if new is not None else mark_safe("")
            if old is not None:
                deleted.append(Line("del", i1 + k + 1, None, old_html))
            if new is not None:
                inserted.append(Line("add", None, j1 + k + 1, new_html))
        rows += deleted + inserted
        pairs += [Pair(left, right) for left, right in zip_longest(deleted, inserted)]
    return rows, pairs


def _value(value: Any) -> str:
    if value is None or value == "":
        return "—"  # em dash: nothing
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _fields(before: str, after: str) -> list[FieldChange] | None:
    """Two JSON objects as the keys that changed; None if they are not JSON objects (the plain diff shows)."""
    try:
        old = json.loads(before) if before.strip() else {}
        new = json.loads(after) if after.strip() else {}
    except ValueError:
        return None
    if not isinstance(old, dict) or not isinstance(new, dict):
        return None
    changes: list[FieldChange] = []
    for key in sorted(set(old) | set(new), key=str):
        was, now = old.get(key), new.get(key)
        if key in old and key in new and was == now:
            continue
        status = "added" if key not in old else "removed" if key not in new else "changed"
        changes.append(
            FieldChange(str(key), _value(was) if key in old else "—", _value(now) if key in new else "—", status)
        )
    return changes


def _anchor(path: str, used: set[str]) -> str:
    base = "diff-" + (slugify(path) or "file")
    anchor, number = base, 2
    while anchor in used:
        anchor, number = f"{base}-{number}", number + 1
    used.add(anchor)
    return anchor


def build(entries: Iterable[Entry]) -> DiffView:
    """The view of these changes. Unchanged entries are left out; FIELDS entries come first."""
    labels = {"added": _("added"), "changed": _("changed"), "removed": _("removed")}
    files: list[FileView] = []
    used: set[str] = set()
    budget = PAGE_LINE_BUDGET
    for entry in entries:
        before, after = str(entry.before or ""), str(entry.after or "")
        if before == after:
            continue
        kind = FIELDS if getattr(entry, "kind", FILE) == FIELDS else FILE
        status = "added" if not before else "removed" if not after else "changed"
        common = {
            "path": str(entry.path),
            "anchor": _anchor(str(entry.path), used),
            "kind": kind,
            "status": status,
            "status_label": labels[status],
            "title": str(getattr(entry, "title", "") or ""),
            "secret": bool(getattr(entry, "secret", False)),
        }
        if common["secret"]:  # whether it changed, nothing of its contents
            files.append(FileView(added=0, removed=0, **common))
            continue
        size = before.count("\n") + after.count("\n") + 2
        if len(before) + len(after) > MAX_FILE_BYTES or size > MAX_FILE_LINES or size > budget:
            files.append(
                FileView(
                    added=0,
                    removed=0,
                    too_large=True,
                    lines_before=len(before.splitlines()),
                    lines_after=len(after.splitlines()),
                    **common,
                )
            )
            continue
        budget -= size
        rows, pairs = _cached_diff(before, after)
        fields = _fields(before, after) if kind == FIELDS else None
        lines = [] if fields is not None else [r for r in rows if isinstance(r, Line)]  # values aren't lines
        added = sum(1 for r in lines if r.kind == "add")
        removed = sum(1 for r in lines if r.kind == "del")
        one_sided = status in {"added", "removed"}
        files.append(
            FileView(
                added=added,
                removed=removed,
                rows=rows,
                pairs=pairs,
                one_sided=one_sided,
                collapsed=added + removed > (COLLAPSE_NEW_OVER if one_sided else COLLAPSE_OVER),
                fields=fields,
                note=str(getattr(entry, "note", "") or ""),
                **common,
            )
        )
    files.sort(key=lambda f: f.kind != FIELDS)  # stable: the values first
    return DiffView(files)
