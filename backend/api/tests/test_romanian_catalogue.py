"""The admin's Romanian catalogue (locale/ro/LC_MESSAGES/django.po, docs/admin-romanian.md) is complete and safe to
compile: every text our code shows (superapp/, read as `make messages` reads it) is in it, translated and not fuzzy,
each translation keeps its placeholders, plurals have Romanian's three forms, and ș ț have the comma below. No
database and no settings, so CI runs it in a few seconds:

    python -m pytest -q tests/test_romanian_catalogue.py      # from backend/api

A failure lists the texts: run `make messages`, translate them in the .po, `make compilemessages`.
"""

import ast
import collections
import gettext
import io
import re
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[1]
CATALOGUE = API / "locale" / "ro" / "LC_MESSAGES" / "django.po"
# The admin's JavaScript (Django's date shortcuts and permission picker): what Django's own Romanian leaves out.
CATALOGUES = (CATALOGUE, CATALOGUE.with_name("djangojs.po"))
ROMANIAN_PLURALS = "nplurals=3; plural=(n==1?0:(((n%100>19)||((n%100==0)&&(n!=0)))?2:1));"
PLACEHOLDER = re.compile(r"%\(\w+\)[sdif]|%[sdif]|\{\w*(?:![rsa])?(?::[^{}]*)?\}")


def _unquote(lines):
    return "".join(line[line.index('"') + 1:-1] for line in lines)


def entries(catalogue=CATALOGUE):
    """(flags, msgid, msgid_plural or None, [msgstr…]) of every entry but the header."""
    found = []
    for block in catalogue.read_text(encoding="utf-8").strip().split("\n\n"):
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


def every_entry():
    """(flags, msgid, msgid_plural or None, [msgstr…]) of both catalogues' entries, without their headers."""
    return [entry for catalogue in CATALOGUES for entry in entries(catalogue)[1:]]


@pytest.mark.parametrize("catalogue", CATALOGUES, ids=lambda path: path.name)
def test_the_header_says_romanian_with_three_plural_forms(catalogue):
    _flags, msgid, _plural, (header,) = entries(catalogue)[0]
    assert msgid == ""
    assert "Language: ro\\n" in header
    assert f"Plural-Forms: {ROMANIAN_PLURALS}\\n" in header


def test_every_entry_is_translated_and_none_is_fuzzy():
    problems = [msgid for flags, msgid, _plural, strs in every_entry() if "fuzzy" in flags or not all(strs)]
    assert not problems, f"{len(problems)} untranslated or fuzzy (make messages lists them): {problems[:10]}"


def test_plurals_have_three_forms():
    problems = [msgid for _flags, msgid, plural, strs in every_entry() if plural is not None and len(strs) != 3]
    assert not problems, problems


def test_translations_keep_their_placeholders():
    """Each form keeps its English text's placeholders: msgstr[0] the singular's, the others the plural's. The "one"
    form may leave out a named count ("o stație" for "%(count)s station"); a positional one (%d, {0}) must stay, or
    the formatting fails."""
    problems = []
    for _flags, msgid, plural, strs in every_entry():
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
    problems = [msgid for _flags, msgid, _plural, strs in every_entry() if re.search("[şţŞŢ]", "".join(strs))]
    assert not problems, problems


# ------------------------------------------------------------------------------------- every text the code shows

# The gettext functions `make messages` reads (Django's makemessages keywords): name -> where the context, the text
# and the plural are among the arguments.
KEYWORDS = {
    **dict.fromkeys(("_", "gettext", "gettext_lazy", "gettext_noop", "ugettext", "ugettext_lazy"), (None, 0, None)),
    **dict.fromkeys(("ngettext", "ngettext_lazy", "ungettext", "ungettext_lazy"), (None, 0, 1)),
    **dict.fromkeys(("pgettext", "pgettext_lazy"), (0, 1, None)),
    **dict.fromkeys(("npgettext", "npgettext_lazy"), (0, 1, 2)),
}
SKIPPED_FOLDERS = {"tests", "migrations", "node_modules", "staticfiles", "__pycache__"}
TEMPLATE_CALL = re.compile(r"(?<![\w.])(_|gettext|ngettext|pgettext|npgettext)\(")
ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}


def _unescape(text):
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m.group(1), "\\" + m.group(1)), text)


def catalogue():
    """{(context or None, msgid): (flags, [msgstr…])} of every entry but the header."""
    return {(context, msgid): (flags, strs) for context, msgid, flags, strs in _in_order()}


def _in_order(path=CATALOGUE):
    """(context or None, msgid, flags, [msgstr…]) of every entry but the header, as the file has them."""
    found = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8").strip())[1:]:
        fields, current = {}, None
        for line in block.splitlines():
            if line.startswith("#"):
                continue
            if line.startswith('"'):
                fields[current].append(line)
            else:
                current = line.split(" ", 1)[0]
                fields[current] = [line]
        flags = " ".join(line for line in block.splitlines() if line.startswith("#,"))
        context = _unescape(_unquote(fields["msgctxt"])) if "msgctxt" in fields else None
        strs = [_unquote(value) for key, value in fields.items() if key.startswith("msgstr")]
        found.append((context, _unescape(_unquote(fields["msgid"])), flags, strs))
    return found


@pytest.mark.parametrize("path", CATALOGUES, ids=lambda path: path.name)
def test_no_text_is_in_the_catalogue_twice(path):
    """A block added by hand (at the end, to merge without conflicts) that repeats an entry: msgfmt refuses the whole
    catalogue, and the image's build stops. `make messages` sorts such blocks into place; keep one of the two."""
    counts = collections.Counter((context, msgid) for context, msgid, _flags, _strs in _in_order(path))
    assert [key for key, count in counts.items() if count > 1] == []


def test_the_python_build_carries_every_translation():
    """superapp/catalogues.py builds the .mo where GNU gettext isn't (runserver, the tests, make compilemessages): read
    back as gettext reads a .mo, it holds every entry of the .po, with its context and plural forms."""
    from superapp import catalogues

    built = gettext.GNUTranslations(io.BytesIO(catalogues.compiled(CATALOGUE)))
    for (context, msgid), (_flags, strs) in catalogue().items():
        key = msgid if context is None else f"{context}\x04{msgid}"
        found = [built._catalog.get((key, index)) for index in range(len(strs))] if len(strs) > 1 else [built._catalog.get(key)]
        assert found == [_unescape(text) for text in strs], msgid
    assert built.info()["plural-forms"] == ROMANIAN_PLURALS


def _source_files():
    root = API / "superapp"
    for path in sorted(root.rglob("*")):
        parts = set(path.relative_to(root).parts)
        if path.suffix in (".py", ".html", ".txt") and not parts & SKIPPED_FOLDERS and path.is_file():
            yield path


def _calls(path):
    """The gettext calls in a file: a Python file's own, a template's through Django's templatize (what
    makemessages hands to xgettext)."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        yield from (node for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Call))
        return
    from django.utils.translation.template import templatize

    code = templatize(text, origin=str(path))
    for match in TEMPLATE_CALL.finditer(code):
        end = _closing_parenthesis(code, match.end())
        yield ast.parse(code[match.start():end + 1], mode="eval").body


def _closing_parenthesis(code, start):
    depth, quote, index = 1, None, start
    while depth:
        char = code[index]
        if quote:
            if char == "\\":
                index += 1
            elif char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        index += 1
    return index - 1


def _texts():
    """(file, line, context, text, plural) of every gettext call with literal texts, and the calls whose text is
    built before gettext sees it (an f-string or "..." % x: never translated)."""
    texts, built = [], []
    for path in _source_files():
        where = str(path.relative_to(API))
        for call in _calls(path):
            name = getattr(call.func, "id", None) or getattr(call.func, "attr", None)
            if name not in KEYWORDS:
                continue
            context_at, text_at, plural_at = KEYWORDS[name]
            wanted = [at for at in (context_at, text_at, plural_at) if at is not None]
            if len(call.args) <= max(wanted):
                continue
            args = [call.args[at] for at in wanted]
            if any(isinstance(arg, ast.JoinedStr) or isinstance(arg, ast.BinOp) and isinstance(arg.op, ast.Mod)
                   for arg in args):
                built.append(f"{where}:{call.lineno}")
                continue
            if not all(isinstance(arg, ast.Constant) and isinstance(arg.value, str) for arg in args):
                continue  # a variable: its texts come from somewhere else
            value = {at: call.args[at].value for at in wanted}
            texts.append((where, call.lineno, value.get(context_at), value[text_at], value.get(plural_at)))
    return texts, built


def test_every_text_the_code_shows_is_translated():
    known = catalogue()
    missing = []
    for where, line, context, text, plural in _texts()[0]:
        if not text:
            continue
        flags, strs = known.get((context, text), ("", []))
        if not strs or not all(strs) or "fuzzy" in flags or plural is not None and len(strs) != 3:
            missing.append(f"{where}:{line} {text!r}")
    assert not missing, (
        f"{len(missing)} texts have no Romanian (make messages, translate them in {CATALOGUE.relative_to(API)}): "
        + "; ".join(missing[:20])
    )


def test_the_code_writes_its_texts_in_english():
    """The code says it in English and the catalogue in Romanian: a Romanian msgid shows Romanian in the English
    tests and can't be reworded in the .po. Names ("Radio Creștin", "Resurse Creștine") and quoted page titles („Contul
    meu”) may stay."""
    quoted = re.compile(r"Radio Creștin|Resurse Creștine|„[^”]*”|\"[^\"]*\"")
    romanian = sorted({f"{where}:{line} {text!r}" for where, line, _context, text, _plural in _texts()[0]
                       if re.search("[ăâîșțĂÂÎȘȚ]", quoted.sub("", text))})
    assert not romanian, romanian[:20]


def test_no_text_is_formatted_before_gettext_sees_it():
    """_(f"Station {name}") or _("Station %s" % name) is never in the catalogue: format after, _("Station %(name)s")
    % {"name": name}."""
    built = _texts()[1]
    assert not built, built


# ------------------------------------------------------------------- what our apps show goes through gettext at all

OUR_APPS = ("radio_crestin", "partners", "radio_crestin_scraping")
RELATIONS = {"ForeignKey", "OneToOneField", "ManyToManyField"}
LABELS = {"verbose_name", "verbose_name_plural", "help_text", "label", "description", "short_description",
          "empty_label", "title"}
MESSAGES = {"success", "error", "warning", "info", "add_message", "message_user"}
TRANSLATING = {"_", "gettext", "gettext_lazy", "pgettext", "pgettext_lazy", "ngettext", "ngettext_lazy"}


def _wordy(node):
    """Text with words in it: a string, or an f-string whose own parts (not what it puts in) have letters."""
    if isinstance(node, ast.JoinedStr):
        return any(_wordy(part) for part in node.values if isinstance(part, ast.Constant))
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and any(char.isalpha() for char in node.value)


def _translated(node):
    return isinstance(node, ast.Call) and (getattr(node.func, "id", None) or getattr(node.func, "attr", None)) in TRANSLATING


def _untranslated_in(tree):
    """Model fields without a translated label (Django would show "photo url"), and labels or admin messages
    written as plain text."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for statement in node.body:
                call = statement.value if isinstance(statement, ast.Assign) else None
                kind = getattr(getattr(call, "func", None), "attr", "")
                if not (isinstance(call, ast.Call) and getattr(call.func, "value", None) is not None
                        and getattr(call.func.value, "id", "") == "models"
                        and (kind.endswith("Field") or kind in RELATIONS)):
                    continue
                named = {keyword.arg: keyword.value for keyword in call.keywords}
                label = named.get("verbose_name") or (call.args[0] if call.args and kind not in RELATIONS else None)
                if not _translated(label):
                    yield statement.lineno, f"{ast.unparse(statement.targets[0])} has no _() label"
        elif isinstance(node, ast.Call):
            for keyword in node.keywords:
                if keyword.arg in LABELS and _wordy(keyword.value):
                    yield node.lineno, f"{keyword.arg}= is plain text"
            if getattr(node.func, "attr", None) in MESSAGES and len(node.args) > 1 and _wordy(node.args[1]):
                yield node.lineno, "the message is plain text"
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and getattr(node.targets[0], "attr", None) in LABELS \
                and _wordy(node.value):
            yield node.lineno, f"{node.targets[0].attr} is plain text"


def test_our_apps_put_every_label_and_message_through_gettext():
    problems = []
    for app in OUR_APPS:
        for path in sorted((API / "superapp" / "apps" / app).rglob("*.py")):
            if {"tests", "migrations"} & set(path.parts):
                continue
            where = path.relative_to(API)
            problems += [f"{where}:{line}: {what}" for line, what in _untranslated_in(ast.parse(path.read_text()))]
    assert not problems, problems[:20]
