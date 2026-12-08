import pytest
from django.core.exceptions import ValidationError

from apps.imports.parsing import MAXIMUM_ROWS, parse_table
from apps.imports.tests.helpers import REGISTER, workbook_bytes


def test_excel_registers_are_read_as_text() -> None:
    table = parse_table(file_name="Register.XLSX", data=workbook_bytes(REGISTER))

    assert table.headers == REGISTER[0]
    assert table.rows == [
        ["1", "Ayesha Khan", "Imran Khan", "0300-1234567", "Class 5", "A", "2015-03-09"],
        ["2", "Bilal Ahmed", "Ahmed Raza", "3211234567", "Class 3", "B", ""],
    ]


def test_blank_rows_are_skipped_and_short_rows_padded() -> None:
    table = parse_table(
        file_name="register.xlsx",
        data=workbook_bytes([[], ["Name", "Class"], [None, None], ["Ayesha"], ["Bilal", "2"]]),
    )

    assert table.headers == ["Name", "Class"]
    assert table.rows == [["Ayesha", ""], ["Bilal", "2"]]


def test_unnamed_header_cells_get_column_names() -> None:
    table = parse_table(file_name="register.csv", data=b"Name,,Class\nAyesha,x,5\n")

    assert table.headers == ["Name", "Column 2", "Class"]


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ("﻿Name,Class\nAyesha,5\n".encode(), ["Ayesha", "5"]),
        (b"Name;Class\nAyesha;5\n", ["Ayesha", "5"]),
        (b"Name\tClass\nAyesha\t5\n", ["Ayesha", "5"]),
        ("Name,Class\nZoë,5\n".encode("cp1252"), ["Zoë", "5"]),
        ("نام,جماعت\nعائشہ,5\n".encode(), ["عائشہ", "5"]),
    ],
)
def test_csv_encodings_and_delimiters_are_detected(data: bytes, expected: list[str]) -> None:
    assert parse_table(file_name="register.csv", data=data).rows == [expected]


@pytest.mark.parametrize(
    ("file_name", "data", "code"),
    [
        ("register.pdf", b"%PDF", "unsupported_file"),
        ("register.xlsx", b"not a workbook", "unreadable_file"),
        ("register.csv", b"Name,Class\n", "empty_file"),
        ("register.csv", b"", "empty_file"),
    ],
)
def test_unusable_files_are_rejected_with_a_reason(file_name: str, data: bytes, code: str) -> None:
    with pytest.raises(ValidationError) as error:
        parse_table(file_name=file_name, data=data)

    assert error.value.error_dict["file"][0].code == code


def test_very_large_registers_are_rejected() -> None:
    data = ("Name\n" + "Student\n" * (MAXIMUM_ROWS + 1)).encode()

    with pytest.raises(ValidationError) as error:
        parse_table(file_name="register.csv", data=data)

    assert error.value.error_dict["file"][0].code == "too_many_rows"
