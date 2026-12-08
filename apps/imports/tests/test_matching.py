import pytest

from apps.imports.fields import STUDENT_FIELDS
from apps.imports.matching import normalise, suggest_mapping


def fields_for(*headers: str) -> list[str | None]:
    return [match.field for match in suggest_mapping(headers, STUDENT_FIELDS)]


def test_headers_are_normalised() -> None:
    assert normalise("  Father's   Name (Urdu) ") == "father s name urdu"


def test_a_typical_school_register_is_mapped() -> None:
    headers = ["Sr #", "Name of Student", "F/Name", "Contact No.", "Class", "Sec", "DOB"]

    assert fields_for(*headers) == [
        None,
        "student_name",
        "father_name",
        "father_phone",
        "class_name",
        "section_name",
        "date_of_birth",
    ]


@pytest.mark.parametrize(
    ("header", "field"),
    [
        ("Student Name", "student_name"),
        ("Father's Name", "father_name"),
        ("Fathers Mobile", "father_phone"),
        ("Cell #", "father_phone"),
        ("Adm. No", "admission_number"),
        ("G.R. No", "admission_number"),
        ("B-Form", "form_b_number"),
        ("Date Of Admission", "admission_date"),
        ("Gendr", "gender"),
        ("نام", "student_name"),
        ("ولدیت", "father_name"),
        ("جماعت", "class_name"),
    ],
)
def test_common_spellings_and_urdu_headers_match(header: str, field: str) -> None:
    assert fields_for(header) == [field]


def test_unrelated_headers_stay_unmapped_with_no_confidence() -> None:
    [match] = suggest_mapping(["Transport Route"], STUDENT_FIELDS)

    assert match.field is None
    assert match.confidence == 0.0


def test_each_field_is_used_once_by_its_best_column() -> None:
    matches = suggest_mapping(["Phone", "Father Mobile"], STUDENT_FIELDS)

    assert [(match.header, match.field) for match in matches] == [
        ("Phone", None),
        ("Father Mobile", "father_phone"),
    ] or [(match.header, match.field) for match in matches] == [
        ("Phone", "father_phone"),
        ("Father Mobile", None),
    ]
    assert sum(match.field == "father_phone" for match in matches) == 1


def test_exact_matches_are_fully_confident() -> None:
    [match] = suggest_mapping(["Admission No"], STUDENT_FIELDS)

    assert match.confidence == 1.0


def test_every_field_has_a_unique_key() -> None:
    keys = [field.key for field in STUDENT_FIELDS]

    assert len(keys) == len(set(keys))
