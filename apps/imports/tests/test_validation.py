from datetime import date

import pytest

from apps.imports.validation import ClassOption, RowResult, class_key, validate_rows

TODAY = date(2026, 12, 9)
CLASSES = [
    ClassOption("Playgroup", ("A",)),
    ClassOption("Class 5", ("A", "B")),
    ClassOption("Class 9", ("Blue",)),
]
COLUMNS = (
    "student_name",
    "father_name",
    "father_phone",
    "class_name",
    "section_name",
    "admission_number",
    "date_of_birth",
    "gender",
    "form_b_number",
)
MAPPING = {key: column for column, key in enumerate(COLUMNS)}
GOOD = ["Ayesha Khan", "Imran Khan", "0300-1234567", "5", "b", "A-101", "09/03/2015", "F", ""]


def check(*rows: list[str], mapping: dict[str, int] | None = None) -> list[RowResult]:
    return validate_rows(rows, mapping or MAPPING, CLASSES, today=TODAY)


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("Class 5", "5"),
        ("class-5", "5"),
        ("5th", "5"),
        ("Grade V", "5"),
        ("V", "5"),
        ("Play Group", "playgroup"),
        ("PLAYGROUP", "playgroup"),
    ],
)
def test_class_names_are_compared_loosely(name: str, key: str) -> None:
    assert class_key(name) == key


def test_a_good_row_is_normalised() -> None:
    [result] = check(GOOD)

    assert result.is_valid
    assert result.row_number == 2
    assert result.values == {
        "student_name": "Ayesha Khan",
        "father_name": "Imran Khan",
        "father_phone": "+923001234567",
        "class_name": "Class 5",
        "section_name": "B",
        "admission_number": "A-101",
        "date_of_birth": "2015-03-09",
        "gender": "female",
    }


@pytest.mark.parametrize(
    ("column", "value", "field", "message"),
    [
        (0, "", "student_name", "This is required."),
        (2, "042 35761234", "father_phone", "Enter a valid Pakistani mobile number"),
        (3, "Class 12", "class_name", "This class is not set up for the campus."),
        (4, "C", "section_name", "This section does not exist in the class."),
        (6, "2015-13-40", "date_of_birth", "Write the date as day/month/year"),
        (6, "01/01/2030", "date_of_birth", "This date is in the future."),
        (7, "other", "gender", "Use male or female."),
        (8, "12345", "form_b_number", "Enter the 13-digit number"),
    ],
)
def test_bad_values_are_reported_on_their_field(
    column: int, value: str, field: str, message: str
) -> None:
    row = list(GOOD)
    row[column] = value

    [result] = check(row)

    assert list(result.errors) == [field]
    assert str(result.errors[field]).startswith(message)


def test_a_single_section_is_chosen_when_left_blank() -> None:
    row = list(GOOD)
    row[3], row[4] = "Class 9", ""

    [result] = check(row)

    assert result.values["section_name"] == "Blue"


def test_a_section_is_required_when_the_class_has_several() -> None:
    row = list(GOOD)
    row[4] = ""

    [result] = check(row)

    assert str(result.errors["section_name"]) == "Choose a section for this class."


def test_repeated_admission_numbers_point_to_the_first_row() -> None:
    first, second = check(GOOD, GOOD)

    assert first.is_valid
    assert str(second.errors["admission_number"]) == (
        "This admission number is already used on row 2."
    )


def test_identity_numbers_are_formatted() -> None:
    row = list(GOOD)
    row[8] = "3520212345671"

    [result] = check(row)

    assert result.values["form_b_number"] == "35202-1234567-1"


def test_unmapped_optional_fields_are_ignored() -> None:
    mapping = {
        key: MAPPING[key] for key in ("student_name", "father_name", "father_phone", "class_name")
    }
    row = ["Ayesha Khan", "Imran Khan", "03001234567", "Playgroup"]

    [result] = check(row, mapping=mapping)

    assert result.is_valid
    assert result.values["section_name"] == "A"


def test_long_values_are_rejected() -> None:
    row = list(GOOD)
    row[0] = "x" * 151

    [result] = check(row)

    assert str(result.errors["student_name"]) == "Keep this under 150 characters."
