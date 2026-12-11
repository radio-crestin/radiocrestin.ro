"""The file formats of import and export (ui/data_exchange.py): CSV, Excel (XLSX), JSON and YAML, with the
names people read in the format list (`label`) and bounded reading.

Reading an import is bounded: the upload is at most `max_bytes()` (the form refuses more at once), and each format
stops as soon as the file has more than `max_rows()` rows, while it is read. A small file can't grow into a big one:
YAML anchors and aliases ("billion laughs") are refused before anything is built, JSON and YAML nested deeper than a
table are refused, and an Excel file (a zip) may unpack to at most `max_unpacked_bytes()`, checked before it is
opened. A refusal is a `FileRefusedError` with the reason in plain words; a CSV file the csv module can't read says
why the same way.

Exports neutralise text cells a spreadsheet would run as a formula (they start with = + - @, a tab or a carriage
return and are no plain number) with a leading ' in CSV and Excel.

The limits are settings, read when a file is read (so the order in which settings are written doesn't matter):

    SUPERAPP_IMPORT_MAX_ROWS = 5000                       # rows per file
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
import zipfile
from typing import Any, Final

import tablib
import yaml
from django.conf import settings
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from import_export.formats.base_formats import CSV, JSON, XLSX, YAML

DEFAULT_MAX_ROWS: Final = 5000
DEFAULT_MAX_BYTES: Final = 5 * 1024 * 1024
DEFAULT_MAX_UNPACKED_BYTES: Final = 50 * 1024 * 1024
# An Excel file is a zip: how many parts it may have.
MAX_ZIP_ENTRIES: Final = 1000
# A table is a list of rows of values: deeper YAML or JSON isn't one.
MAX_NESTING: Final = 10
LIMIT_SETTINGS: Final = {
    "SUPERAPP_IMPORT_MAX_ROWS": DEFAULT_MAX_ROWS,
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


def _too_deep(kind: str) -> FileRefusedError:
    return FileRefusedError(_("The %(kind)s file is nested too deeply to be a table.") % {"kind": kind})


def _depth(value: Any, level: int = 0) -> int:
    """How deep lists and objects nest (stops counting past MAX_NESTING)."""
    if level > MAX_NESTING or not isinstance(value, list | dict):
        return level
    items = value.values() if isinstance(value, dict) else value
    return max((_depth(item, level + 1) for item in items), default=level + 1)


def _text(in_stream: str | bytes, encoding: str | None, kind: str) -> str:
    """The upload as text, in the import's encoding (the library's rule)."""
    if not isinstance(in_stream, bytes):
        return in_stream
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


def _neutralised(dataset: tablib.Dataset) -> tablib.Dataset:
    copy = tablib.Dataset(headers=dataset.headers, title=dataset.title)
    for row in dataset:
        copy.append([neutralise(value) for value in row])
    return copy


class CsvFormat(CSV):  # type: ignore[misc]
    label = gettext_lazy("CSV")

    def create_dataset(self, in_stream: str | bytes, **kwargs: Any) -> tablib.Dataset:
        """Rows counted as they are read; the library builds the table only from a file within the limit."""
        text = _text(in_stream, self.encoding, "CSV")
        limit = max_rows()
        try:
            for number, _row in enumerate(csv.reader(io.StringIO(text))):
                if number > limit:  # row 0 names the columns
                    raise too_many_rows()
        except csv.Error as exc:
            raise FileRefusedError(_("The CSV file can't be read: %(problem)s") % {"problem": str(exc)}) from exc
        return super().create_dataset(text, **kwargs)

    def export_data(self, dataset: tablib.Dataset, **kwargs: Any) -> Any:
        return super().export_data(_neutralised(dataset), **kwargs)


class XlsxFormat(XLSX):  # type: ignore[misc]
    label = gettext_lazy("Excel (XLSX)")

    def create_dataset(self, in_stream: bytes, **kwargs: Any) -> tablib.Dataset:
        """The first sheet, read row by row up to the limit, after checking what the zip unpacks to."""
        import openpyxl  # noqa: PLC0415 - only for an Excel import

        if isinstance(in_stream, str):
            raise FileRefusedError(_("This is not an Excel (XLSX) file."))
        _check_zip(in_stream)
        try:
            book = openpyxl.load_workbook(io.BytesIO(in_stream), read_only=True, data_only=True)
        except (KeyError, ValueError, OSError, zipfile.BadZipFile) as exc:
            raise FileRefusedError(_("This is not an Excel (XLSX) file.")) from exc
        limit = max_rows()
        try:
            rows = book.active.iter_rows(values_only=True)
            dataset = tablib.Dataset()
            dataset.headers = list(next(rows, ()))
            ignore_blanks = getattr(settings, "IMPORT_EXPORT_IMPORT_IGNORE_BLANK_LINES", False)
            for values in rows:
                if ignore_blanks and all(value is None for value in values):
                    continue
                if len(dataset) >= limit:
                    raise too_many_rows()
                dataset.append(list(values))
        finally:
            book.close()
        return dataset

    def export_data(self, dataset: tablib.Dataset, **kwargs: Any) -> Any:
        return super().export_data(_neutralised(dataset), **kwargs)


def _check_zip(data: bytes) -> None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise FileRefusedError(_("This is not an Excel (XLSX) file.")) from exc
    limit = max_unpacked_bytes()
    with archive:
        parts = archive.infolist()
        if len(parts) > MAX_ZIP_ENTRIES or sum(part.file_size for part in parts) > limit:
            raise FileRefusedError(
                _("The Excel file unpacks to too much data: at most %(limit)s MB per import.")
                % {"limit": megabytes(limit)}
            )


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
    dataset = tablib.Dataset()
    if rows:
        dataset.dict = rows
    return dataset


def _loader() -> type[yaml.SafeLoader]:
    return getattr(yaml, "CSafeLoader", yaml.SafeLoader)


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
