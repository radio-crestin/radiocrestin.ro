"""The admin's Romanian catalogue (locale/ro/LC_MESSAGES/django.po, docs/admin-romanian.md) is complete and safe to
compile: every entry translated and none fuzzy, each translation keeps its placeholders, plurals have Romanian's
three forms, and ș ț have the comma below. Standard library only, so CI runs it without Django:

    python3 -m pytest backend/api/tests/test_romanian_catalogue.py
"""

import re
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parents[1] / "locale" / "ro" / "LC_MESSAGES" / "django.po"
ROMANIAN_PLURALS = "nplurals=3; plural=(n==1?0:(((n%100>19)||((n%100==0)&&(n!=0)))?2:1));"
PLACEHOLDER = re.compile(r"%\(\w+\)[sdif]|%[sdif]|\{\w*(?:![rsa])?(?::[^{}]*)?\}")


def _unquote(lines):
    return "".join(line[line.index('"') + 1:-1] for line in lines)


def entries():
    """(flags, msgid, msgid_plural or None, [msgstr…]) of every entry but the header."""
    found = []
    for block in CATALOGUE.read_text(encoding="utf-8").strip().split("\n\n"):
        lines = block.splitlines()
        flags = " ".join(line for line in lines if line.startswith("#,"))
        fields, current = {}, None
        for line in lines:
            if line.startswith("#"):
                continue
            if line.startswith('"'):
                fields[current].append(line)
            else:
                current = line.split(" ", 1)[0]
                fields[current] = [line]
        strs = [_unquote(value) for key, value in fields.items() if key.startswith("msgstr")]
        plural = _unquote(fields["msgid_plural"]) if "msgid_plural" in fields else None
        found.append((flags, _unquote(fields["msgid"]), plural, strs))
    return found


def test_the_header_says_romanian_with_three_plural_forms():
    _flags, msgid, _plural, (header,) = entries()[0]
    assert msgid == ""
    assert "Language: ro\\n" in header
    assert f"Plural-Forms: {ROMANIAN_PLURALS}\\n" in header


def test_every_entry_is_translated_and_none_is_fuzzy():
    problems = [msgid for flags, msgid, _plural, strs in entries()[1:] if "fuzzy" in flags or not all(strs)]
    assert not problems, f"{len(problems)} untranslated or fuzzy (make messages lists them): {problems[:10]}"


def test_plurals_have_three_forms():
    problems = [msgid for _flags, msgid, plural, strs in entries()[1:] if plural is not None and len(strs) != 3]
    assert not problems, problems


def test_translations_keep_their_placeholders():
    """Each form keeps its English text's placeholders: msgstr[0] the singular's, the others the plural's. The "one"
    form may leave out a named count ("o stație" for "%(count)s station"); a positional one (%d, {0}) must stay, or
    the formatting fails."""
    problems = []
    for _flags, msgid, plural, strs in entries()[1:]:
        for form, text in enumerate(strs):
            source = msgid if plural is None or form == 0 else plural
            wanted, got = set(PLACEHOLDER.findall(source)), set(PLACEHOLDER.findall(text))
            allowed = wanted | set(PLACEHOLDER.findall(plural or ""))
            missing = wanted - got
            if plural is not None and form == 0:
                missing = {p for p in missing if not p.startswith("%(")}
            if missing or got - allowed:
                problems.append((msgid, text))
    assert not problems, problems[:10]


def test_s_and_t_have_the_comma_below():
    problems = [msgid for _flags, msgid, _plural, strs in entries()[1:] if re.search("[şţŞŢ]", "".join(strs))]
    assert not problems, problems
