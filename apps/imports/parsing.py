import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import PurePath

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from django_stubs_ext import StrOrPromise
from openpyxl import load_workbook

MAXIMUM_ROWS = 5000
MAXIMUM_COLUMNS = 60
_TEXT_ENCODINGS = ("utf-8-sig", "cp1252")


@dataclass(frozen=True, slots=True)
class ParsedTable:
    headers: list[str]
    rows: list[list[str]]


def parse_table(*, file_name: str, data: bytes) -> ParsedTable:
    extension = PurePath(file_name).suffix.lower()
    if extension == ".xlsx":
        grid = _read_workbook(data)
    elif extension == ".csv":
        grid = _read_csv(data)
    else:
        raise _file_error(_("Upload an Excel (.xlsx) or CSV file."), "unsupported_file")
    return _to_table(grid)


def _read_workbook(data: bytes) -> list[list[str]]:
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as error:
        raise _file_error(_("This Excel file could not be opened."), "unreadable_file") from error
    sheet = workbook.worksheets[0]
    grid = [
        [_cell_text(value) for value in row[:MAXIMUM_COLUMNS]]
        for row in sheet.iter_rows(values_only=True, max_row=MAXIMUM_ROWS + 50)
    ]
    workbook.close()
    return grid


def _read_csv(data: bytes) -> list[list[str]]:
    text = _decode(data)
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(text[:4096], ",;\t")
    except csv.Error:
        dialect = csv.excel
    return [
        [cell.strip() for cell in row[:MAXIMUM_COLUMNS]]
        for row in csv.reader(io.StringIO(text), dialect)
    ]


def _decode(data: bytes) -> str:
    for encoding in _TEXT_ENCODINGS:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise _file_error(_("This CSV file uses an unknown text encoding."), "unreadable_file")


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _to_table(grid: list[list[str]]) -> ParsedTable:
    filled = [row for row in grid if any(row)]
    if len(filled) <= 1:
        raise _file_error(_("The file needs a header row and at least one student."), "empty_file")
    header, *rows = filled
    if len(rows) > MAXIMUM_ROWS:
        raise _file_error(_("Import at most 5,000 students at a time."), "too_many_rows")
    width = max(len(row) for row in filled)
    headers = [cell or f"Column {index + 1}" for index, cell in enumerate(_pad(header, width))]
    return ParsedTable(headers=headers, rows=[_pad(row, width) for row in rows])


def _pad(row: list[str], width: int) -> list[str]:
    return row + [""] * (width - len(row))


def _file_error(message: StrOrPromise, code: str) -> ValidationError:
    return ValidationError({"file": ValidationError(message, code=code)})
