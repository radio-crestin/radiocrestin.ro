"""The file formats of import and export (ui/data_exchange.py): CSV, Excel (XLSX), JSON and YAML, with the
names people read in the format list (`label`) and bounded reading.

Reading an import is bounded: the upload is at most `max_bytes()` (the form refuses more at once), and each format
stops as soon as the file has more than `max_rows()` rows or a row has more than `max_columns()` cells, while it is
read. A small file can't grow into a big one: YAML anchors and aliases ("billion laughs") are refused before anything
is built, YAML's base-60 numbers ("1:30:00") stay text, JSON and YAML nested deeper than a table are refused, and an
Excel file (a zip) may unpack to at most `max_unpacked_bytes()`, checked before it is opened. Its XML is read once
with expat before openpyxl reads any (`_XmlScan`): no part may declare XML entities (a DOCTYPE, whatever the part's
name), and rows, cells and other elements are counted there, as the XML says them, not as the file declares its
size. The table is bounded too, not only the file: no row is padded past `max_columns()` (the CSV reader pads each
row to the header's width, openpyxl to the sheet's declared width or a row's last cell), and the text of all cells
together is at most `max_chars()` (one shared string of an Excel file may fill any number of cells). A refusal is a
`FileRefusedError` with the reason in plain words; a CSV file the csv module can't read says why the same way.

Exports neutralise text cells a spreadsheet would run as a formula (they start with = + - @, a tab or a carriage
return and are no plain number) with a leading ' in CSV and Excel; an import of those formats drops that ' again
(`restore`), so an exported file imports back as it was ("+49 30 1234567", not "'+49 30 1234567").

The limits are settings, read when a file is read (so the order in which settings are written doesn't matter):

    SUPERAPP_IMPORT_MAX_ROWS = 5000                       # rows per file
    SUPERAPP_IMPORT_MAX_COLUMNS = 500                     # columns per file
    SUPERAPP_IMPORT_MAX_CHARS = 10 * 1024 * 1024          # characters of text per file, all cells together
    SUPERAPP_IMPORT_MAX_BYTES = 5 * 1024 * 1024           # bytes per upload
    SUPERAPP_IMPORT_MAX_UNPACKED_BYTES = 50 * 1024 * 1024  # what an Excel file may unpack to

A limit set to anything but a whole number above zero stops `manage.py check` (admin_portal.E107, ui/checks.py):
there is no "no limit".

Which formats an admin offers: the project's own `IMPORT_FORMATS` / `EXPORT_FORMATS` / `IMPORT_EXPORT_FORMATS`
(django-import-export's settings) or an admin's `import_formats` / `export_formats` win; without them, `FORMATS`.
Wherever django-import-export's plain CSV, XLSX, JSON or YAML class is listed, its bounded subclass here is used.
"""

from __future__ import annotations

import csv
import io
import json
import re
import xml.parsers.expat
import zipfile
import zlib
from typing import Any, Final

import tablib
import yaml
from django.conf import settings
from django.utils.formats import number_format
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from import_export.formats.base_formats import CSV, JSON, XLSX, YAML

DEFAULT_MAX_ROWS: Final = 5000
DEFAULT_MAX_COLUMNS: Final = 500
DEFAULT_MAX_CHARS: Final = 10 * 1024 * 1024
DEFAULT_MAX_BYTES: Final = 5 * 1024 * 1024
DEFAULT_MAX_UNPACKED_BYTES: Final = 50 * 1024 * 1024
# An Excel file is a zip: how many parts it may have.
MAX_ZIP_ENTRIES: Final = 1000
# A table is a list of rows of values: deeper YAML or JSON isn't one.
MAX_NESTING: Final = 10
# What an Excel file's XML may hold (_XmlScan): elements per cell or shared string (its value, formula, text runs),
# and elements in the whole file besides rows, cells and shared strings (styles, columns, merged cells, links).
MAX_CELL_ELEMENTS: Final = 100
MAX_OTHER_ELEMENTS: Final = 200_000
EXCEL_MAX_ROW: Final = 1_048_576
SPREADSHEET_XML: Final = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_ROW: Final = f"{SPREADSHEET_XML} row"
_SHARED_STRING: Final = f"{SPREADSHEET_XML} si"
_CELL_REFERENCE: Final = re.compile(r"\$?([A-Za-z]{1,3})\$?\d+")
LIMIT_SETTINGS: Final = {
    "SUPERAPP_IMPORT_MAX_ROWS": DEFAULT_MAX_ROWS,
    "SUPERAPP_IMPORT_MAX_COLUMNS": DEFAULT_MAX_COLUMNS,
    "SUPERAPP_IMPORT_MAX_CHARS": DEFAULT_MAX_CHARS,
    "SUPERAPP_IMPORT_MAX_BYTES": DEFAULT_MAX_BYTES,
    "SUPERAPP_IMPORT_MAX_UNPACKED_BYTES": DEFAULT_MAX_UNPACKED_BYTES,
}

FORMULA_START: Final = ("=", "+", "-", "@", "\t", "\r")
_NUMBER = re.compile(r"[+-]?(\d+([.,]\d+)*|[.,]\d+)([eE][+-]?\d+)?")


class FileRefusedError(ValueError):
    """The file isn't read any further; `str()` says why, in plain words."""


def _limit(name: str) -> int:
    return int(getattr(settings, name, None) or LIMIT_SETTINGS[name])


def max_rows() -> int:
    """`SUPERAPP_IMPORT_MAX_ROWS`: rows per import file (after the row that names the columns)."""
    return _limit("SUPERAPP_IMPORT_MAX_ROWS")


def max_columns() -> int:
    """`SUPERAPP_IMPORT_MAX_COLUMNS`: columns per import file; no row is padded past it."""
    return _limit("SUPERAPP_IMPORT_MAX_COLUMNS")


def max_chars() -> int:
    """`SUPERAPP_IMPORT_MAX_CHARS`: the characters of text an import file holds, all its cells together (in an Excel
    file a shared string counts in every cell that shows it)."""
    return _limit("SUPERAPP_IMPORT_MAX_CHARS")


def max_bytes() -> int:
    """`SUPERAPP_IMPORT_MAX_BYTES`: the largest upload an import takes."""
    return _limit("SUPERAPP_IMPORT_MAX_BYTES")


def max_unpacked_bytes() -> int:
    """`SUPERAPP_IMPORT_MAX_UNPACKED_BYTES`: what an Excel file (a zip) may unpack to."""
    return _limit("SUPERAPP_IMPORT_MAX_UNPACKED_BYTES")


def megabytes(size: int) -> str:
    """A byte count as people read it in a limit: "5", "0.5"."""
    value = size / (1024 * 1024)
    return f"{value:.0f}" if value >= 10 or value == int(value) else f"{value:.1f}"


def too_many_rows() -> FileRefusedError:
    return FileRefusedError(_("Too many rows: at most %(limit)d per import.") % {"limit": max_rows()})


def too_many_columns() -> FileRefusedError:
    return FileRefusedError(_("Too many columns: at most %(limit)d per import.") % {"limit": max_columns()})


def too_much_text() -> FileRefusedError:
    limit = number_format(max_chars(), force_grouping=True)
    return FileRefusedError(_("Too much text: at most %(limit)s characters per import.") % {"limit": limit})


def _too_deep(kind: str) -> FileRefusedError:
    return FileRefusedError(_("The %(kind)s file is nested too deeply to be a table.") % {"kind": kind})


def _depth(value: Any, level: int = 0) -> int:
    """How deep lists and objects nest (stops counting past MAX_NESTING)."""
    if level > MAX_NESTING or not isinstance(value, list | dict):
        return level
    items = value.values() if isinstance(value, dict) else value
    return max((_depth(item, level + 1) for item in items), default=level + 1)


def _text(in_stream: str | bytes, encoding: str | None, kind: str) -> str:
    """The upload as text, in the import's encoding (the library's rule), at most `max_chars()` long."""
    text = _decoded(in_stream, encoding, kind) if isinstance(in_stream, bytes) else in_stream
    if len(text) > max_chars():
        raise too_much_text()
    return text


def _decoded(in_stream: bytes, encoding: str | None, kind: str) -> str:
    try:
        return in_stream.decode(encoding or "utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FileRefusedError(
            _("The %(kind)s file isn't UTF-8 text. Save it as UTF-8 (in Excel: “CSV UTF-8”) and choose it again.")
            % {"kind": kind}
        ) from exc


def neutralise(value: Any) -> Any:
    """One exported cell: text that a spreadsheet would run as a formula gets a leading ' (CSV injection); numbers,
    also negative ones written as text, stay as they are."""
    if isinstance(value, str) and value.startswith(FORMULA_START) and not _NUMBER.fullmatch(value):
        return "'" + value
    return value


def restore(value: Any) -> Any:
    """One imported cell: what `neutralise` wrote, without its leading '."""
    if isinstance(value, str) and value.startswith("'") and neutralise(value[1:]) != value[1:]:
        return value[1:]
    return value


def _neutralised(dataset: tablib.Dataset) -> tablib.Dataset:
    return _each_cell(dataset, neutralise)


def _restored(dataset: tablib.Dataset) -> tablib.Dataset:
    return _each_cell(dataset, restore)


def _each_cell(dataset: tablib.Dataset, change: Any) -> tablib.Dataset:
    copy = tablib.Dataset(headers=dataset.headers, title=dataset.title)
    for row in dataset:
        copy.append([change(value) for value in row])
    return copy


class CsvFormat(CSV):  # type: ignore[misc]
    label = gettext_lazy("CSV")

    def create_dataset(self, in_stream: str | bytes, **kwargs: Any) -> tablib.Dataset:
        """Rows and their cells counted as they are read; the library builds the table only from a file within the
        limits (it pads every row to the header's width)."""
        text = _text(in_stream, self.encoding, "CSV")
        limit, columns = max_rows(), max_columns()
        try:
            for number, row in enumerate(csv.reader(io.StringIO(text))):
                if number > limit:  # row 0 names the columns
                    raise too_many_rows()
                if len(row) > columns:
                    raise too_many_columns()
        except csv.Error as exc:
            raise FileRefusedError(_("The CSV file can't be read: %(problem)s") % {"problem": str(exc)}) from exc
        return _restored(super().create_dataset(text, **kwargs))

    def export_data(self, dataset: tablib.Dataset, **kwargs: Any) -> Any:
        return super().export_data(_neutralised(dataset), **kwargs)


class XlsxFormat(XLSX):  # type: ignore[misc]
    label = gettext_lazy("Excel (XLSX)")

    def create_dataset(self, in_stream: bytes, **kwargs: Any) -> tablib.Dataset:
        """The first sheet, read row by row up to the limits, after checking the zip's parts."""
        import openpyxl  # noqa: PLC0415 - only for an Excel import

        if isinstance(in_stream, str):
            raise FileRefusedError(_("This is not an Excel (XLSX) file."))
        _check_zip(in_stream)
        try:
            book = openpyxl.load_workbook(io.BytesIO(in_stream), read_only=True, data_only=True)
        except (KeyError, ValueError, OSError, zipfile.BadZipFile) as exc:
            raise _not_excel() from exc
        try:
            return _restored(_sheet_table(book.active))
        finally:
            book.close()

    def export_data(self, dataset: tablib.Dataset, **kwargs: Any) -> Any:
        return super().export_data(_neutralised(dataset), **kwargs)


def _sheet_table(sheet: Any) -> tablib.Dataset:
    """The sheet's rows as a table. openpyxl pads every row to the sheet's declared width, so that width is checked
    before the first row; each row's cells are counted as it is read (`_CellBudget`)."""
    if (sheet.max_column or 0) > max_columns():
        raise too_many_columns()
    limit, budget = max_rows(), _CellBudget()
    rows = sheet.iter_rows(values_only=True)
    dataset = tablib.Dataset()
    dataset.headers = budget.take(next(rows, ()))
    ignore_blanks = getattr(settings, "IMPORT_EXPORT_IMPORT_IGNORE_BLANK_LINES", False)
    for values in rows:
        if ignore_blanks and all(value is None for value in values):
            continue
        if len(dataset) >= limit:
            raise too_many_rows()
        dataset.append(budget.take(values))
    return dataset


class _CellBudget:
    """What a sheet's rows may hold: `max_columns()` cells each, `max_chars()` characters of text in all."""

    def __init__(self) -> None:
        self.columns = max_columns()
        self.chars_left = max_chars()

    def take(self, values: tuple[Any, ...]) -> list[Any]:
        if len(values) > self.columns:
            raise too_many_columns()
        self.chars_left -= sum(len(str(value)) for value in values if value is not None)
        if self.chars_left < 0:
            raise too_much_text()
        return list(values)


def _check_zip(data: bytes) -> None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise _not_excel() from exc
    limit = max_unpacked_bytes()
    with archive:
        parts = archive.infolist()
        if len(parts) > MAX_ZIP_ENTRIES or sum(part.file_size for part in parts) > limit:
            raise FileRefusedError(
                _("The Excel file unpacks to too much data: at most %(limit)s MB per import.")
                % {"limit": megabytes(limit)}
            )
        scan = _XmlScan()
        for part in parts:  # every part: openpyxl finds a sheet by its content type, whatever its name
            scan.read(archive, part)


def _refuse_doctype(*_args: Any) -> None:
    raise FileRefusedError(
        _(
            "The Excel file declares XML entities (a DOCTYPE): they aren't accepted in an import. Save it from Excel "
            "again."
        )
    )


def _too_large() -> FileRefusedError:
    return FileRefusedError(
        _("The Excel file is too large to import: at most %(rows)d rows of %(columns)d columns.")
        % {"rows": max_rows(), "columns": max_columns()}
    )


def _not_excel() -> FileRefusedError:
    return FileRefusedError(_("This is not an Excel (XLSX) file."))


class _XmlScan:
    """Every XML part of an Excel file, read with expat one element at a time (nothing kept) before openpyxl reads
    any of it. openpyxl builds a whole row before it hands it over, pads it to its last cell's column, and keeps
    every element it doesn't use, so the file's own word (its declared width) isn't enough:

    - no DOCTYPE: Excel never writes one, and its entities are what make an XML part expand;
    - a row has at most `max_columns()` cells (openpyxl reads every element of a row as a cell), none of them past
      that column, and at most MAX_CELL_ELEMENTS elements for each column it may have;
    - a part has at most Excel's last row of rows, none numbered past it (openpyxl yields each missing row);
    - shared strings: one for each cell of the largest table at most, MAX_CELL_ELEMENTS elements each;
    - everything else (styles, columns, merged cells, links): MAX_OTHER_ELEMENTS in the whole file.

    A part expat can't read is no XML (an image), or breaks where openpyxl's parser, expat too, stops as well."""

    def __init__(self) -> None:
        self.columns = max_columns()
        self.strings_left = (max_rows() + 1) * self.columns
        self.others_left = MAX_OTHER_ELEMENTS

    def read(self, archive: zipfile.ZipFile, part: zipfile.ZipInfo) -> None:
        self.depth = self.group = self.group_left = self.rows = self.cells = self.column = 0
        self.in_row = False
        parser = xml.parsers.expat.ParserCreate(namespace_separator=" ")
        parser.StartDoctypeDeclHandler = _refuse_doctype
        parser.StartElementHandler = self._start
        parser.EndElementHandler = self._end
        try:
            with archive.open(part) as source:
                parser.ParseFile(source)
        except xml.parsers.expat.ExpatError:
            return
        except (OSError, EOFError, RuntimeError, NotImplementedError, zipfile.BadZipFile, zlib.error) as exc:
            raise _not_excel() from exc

    def _start(self, name: str, attributes: dict[str, str]) -> None:
        self.depth += 1
        if self.group:
            self._inside(attributes)
        elif name == _ROW:
            self.rows += 1
            if self.rows > EXCEL_MAX_ROW or _row_number(attributes.get("r")) > EXCEL_MAX_ROW:
                raise _too_large()
            self._open(self.columns * MAX_CELL_ELEMENTS, row=True)
        elif name == _SHARED_STRING:
            self.strings_left -= 1
            if self.strings_left < 0:
                raise _too_large()
            self._open(MAX_CELL_ELEMENTS, row=False)
        else:
            self.others_left -= 1
            if self.others_left < 0:
                raise _too_large()

    def _end(self, _name: str) -> None:
        if self.depth == self.group:
            self.group = 0
        self.depth -= 1

    def _open(self, elements: int, *, row: bool) -> None:
        self.group, self.group_left, self.in_row = self.depth, elements, row
        self.cells = self.column = 0

    def _inside(self, attributes: dict[str, str]) -> None:
        self.group_left -= 1
        if self.group_left < 0:
            raise _too_large()
        if self.in_row and self.depth == self.group + 1:  # a cell
            self.cells += 1
            self.column = _cell_column(attributes.get("r"), self.column)
            if self.cells > self.columns or self.column > self.columns:
                raise too_many_columns()


def _cell_column(reference: str | None, previous: int) -> int:
    """A cell's column as openpyxl reads it: its reference's letters, else the one after the previous cell."""
    if not reference:
        return previous + 1
    found = _CELL_REFERENCE.fullmatch(reference)
    if found is None:
        raise _not_excel()
    column = 0
    for letter in found[1].upper():
        column = column * 26 + ord(letter) - ord("A") + 1
    return column


def _row_number(value: str | None) -> float:
    try:
        return float(value or 0)
    except ValueError:
        return 0.0


class JsonFormat(JSON):  # type: ignore[misc]
    label = gettext_lazy("JSON")

    def create_dataset(self, in_stream: str | bytes, **kwargs: Any) -> tablib.Dataset:
        """A list of rows (objects of column name and value), nested at most MAX_NESTING deep; counted before the
        table is built."""
        try:
            rows = json.loads(_text(in_stream, self.encoding, "JSON"))
        except RecursionError as exc:
            raise _too_deep("JSON") from exc
        except ValueError as exc:
            raise FileRefusedError(_("The JSON file can't be read: %(problem)s") % {"problem": str(exc)}) from exc
        return _table(rows, "JSON")


class YamlFormat(YAML):  # type: ignore[misc]
    label = gettext_lazy("YAML")

    def create_dataset(self, in_stream: str | bytes, **kwargs: Any) -> tablib.Dataset:
        """The file's events first (nothing is built yet): no anchor or alias, no deep nesting, at most
        `max_rows()` rows; then the safe loader."""
        text = _text(in_stream, self.encoding, "YAML")
        _check_yaml_events(text)
        return _table(yaml.load(text, Loader=_loader()), "YAML")  # noqa: S506 - a SafeLoader, checked above


def _table(rows: Any, kind: str) -> tablib.Dataset:
    if _depth(rows) > MAX_NESTING:
        raise _too_deep(kind)
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise FileRefusedError(
            _("The %(kind)s file must be a list of rows, each with its column names and values (as the export writes).")
            % {"kind": kind}
        )
    if len(rows) > max_rows():
        raise too_many_rows()
    if rows and len(rows[0]) > max_columns():  # the first row names the columns
        raise too_many_columns()
    dataset = tablib.Dataset()
    if rows:
        dataset.dict = rows
    return dataset


class _TableLoader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):  # type: ignore[misc]
    """The safe loader without YAML 1.1's base-60 integers ("1:30:00"): PyYAML builds one in time quadratic in its
    length, so a few megabytes of "1:0:0:…" take minutes. Such a value stays text, as a spreadsheet shows it."""


def _int_or_text(loader: Any, node: Any) -> Any:
    value = loader.construct_scalar(node)
    if ":" in value:
        return value
    return loader.construct_yaml_int(node)


_TableLoader.add_constructor("tag:yaml.org,2002:int", _int_or_text)  # this loader only, implicit and !!int alike


def _loader() -> type[yaml.SafeLoader]:
    return _TableLoader


def _check_yaml_events(text: str) -> None:
    depth = 0
    rows = 0
    limit = max_rows()
    try:
        for event in yaml.parse(text, Loader=_loader()):
            if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
                raise FileRefusedError(
                    _(
                        "The YAML file uses anchors or aliases (& and *): they aren't accepted in an import. Write "
                        "every value out, or use CSV."
                    )
                )
            if isinstance(event, yaml.NodeEvent) and depth == 2:  # a row: an item of the top list
                rows += 1
                if rows > limit:
                    raise too_many_rows()
            if isinstance(event, yaml.SequenceStartEvent | yaml.MappingStartEvent):
                depth += 1
                if depth > MAX_NESTING:
                    raise _too_deep("YAML")
            elif isinstance(event, yaml.SequenceEndEvent | yaml.MappingEndEvent):
                depth -= 1
            elif isinstance(event, yaml.DocumentStartEvent):
                depth = 1
    except yaml.YAMLError as exc:
        raise FileRefusedError(
            _("The YAML file can't be read: %(problem)s") % {"problem": str(exc).splitlines()[0]}
        ) from exc


FORMATS = [CsvFormat, XlsxFormat, JsonFormat, YamlFormat]
# django-import-export's plain classes and their bounded subclasses here.
BOUNDED = {CSV: CsvFormat, XLSX: XlsxFormat, JSON: JsonFormat, YAML: YamlFormat}


def bounded(formats: Any) -> list[Any]:
    """`formats` with each plain CSV, XLSX, JSON and YAML class of the library replaced by its bounded subclass."""
    return [BOUNDED.get(fmt, fmt) for fmt in formats]


def _listed(*names: str) -> Any:
    for name in names:
        value = getattr(settings, name, None)
        if value is not None:
            return value
    return None


def import_formats() -> list[Any]:
    """The project's `IMPORT_FORMATS` (or `IMPORT_EXPORT_FORMATS`), else `FORMATS`."""
    listed = _listed("IMPORT_FORMATS", "IMPORT_EXPORT_FORMATS")
    return list(FORMATS) if listed is None else list(listed)


def export_formats() -> list[Any]:
    """The project's `EXPORT_FORMATS` (or `IMPORT_EXPORT_FORMATS`), else `FORMATS`."""
    listed = _listed("EXPORT_FORMATS", "IMPORT_EXPORT_FORMATS")
    return list(FORMATS) if listed is None else list(listed)
