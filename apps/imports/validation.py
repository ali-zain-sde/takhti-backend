import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django_stubs_ext import StrOrPromise

from apps.core.phone import normalize_pakistani_mobile
from apps.imports.matching import normalise

ColumnMapping = Mapping[str, int]

_ROMAN = {
    "i": "1",
    "ii": "2",
    "iii": "3",
    "iv": "4",
    "v": "5",
    "vi": "6",
    "vii": "7",
    "viii": "8",
    "ix": "9",
    "x": "10",
}
_CLASS_WORDS = frozenset({"class", "grade", "std", "standard"})
_ORDINAL = re.compile(r"^(\d+)(?:st|nd|rd|th)$")
_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y")
_IDENTITY_DIGITS = 13
_GENDERS = {
    "male": "male",
    "m": "male",
    "boy": "male",
    "لڑکا": "male",
    "female": "female",
    "f": "female",
    "girl": "female",
    "لڑکی": "female",
}
_LIMITS = {"student_name": 150, "father_name": 150, "admission_number": 20, "address": 255}


@dataclass(frozen=True, slots=True)
class ClassOption:
    name: str
    sections: tuple[str, ...]


@dataclass(slots=True)
class RowResult:
    row_number: int
    values: dict[str, str] = field(default_factory=dict)
    errors: dict[str, StrOrPromise] = field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return not self.errors


def class_key(name: str) -> str:
    words = [_canonical_word(word) for word in normalise(name).split() if word not in _CLASS_WORDS]
    return "".join(words)


def validate_rows(
    rows: Sequence[Sequence[str]],
    mapping: ColumnMapping,
    classes: Sequence[ClassOption],
    *,
    today: date | None = None,
) -> list[RowResult]:
    by_key = {class_key(option.name): option for option in classes}
    current = today or timezone.localdate()
    seen_admissions: dict[str, int] = {}
    results = []
    for index, row in enumerate(rows):
        result = RowResult(row_number=index + 2)
        raw = {key: row[column].strip() for key, column in mapping.items() if column < len(row)}
        for key, validate in _FIELD_RULES.items():
            if key not in mapping:
                continue
            _apply(result, key, validate, raw.get(key, ""), current)
        _check_class(result, raw, by_key)
        _check_duplicate_admission(result, seen_admissions)
        results.append(result)
    return results


def _apply(
    result: RowResult, key: str, rule: Callable[[str, date], str], value: str, today: date
) -> None:
    try:
        cleaned = rule(value, today)
    except ValidationError as error:
        result.errors[key] = error.messages[0]
        return
    if cleaned:
        result.values[key] = cleaned


def _required_text(key: str) -> Callable[[str, date], str]:
    def rule(value: str, _today: date) -> str:
        if not value:
            raise ValidationError(_("This is required."), code="required")
        return _limited(key, value)

    return rule


def _optional_text(key: str) -> Callable[[str, date], str]:
    def rule(value: str, _today: date) -> str:
        return _limited(key, value) if value else ""

    return rule


def _limited(key: str, value: str) -> str:
    limit = _LIMITS.get(key)
    if limit is not None and len(value) > limit:
        raise ValidationError(
            _("Keep this under %(limit)s characters.") % {"limit": limit}, code="too_long"
        )
    return value


def _phone(value: str, _today: date) -> str:
    if not value:
        raise ValidationError(_("This is required."), code="required")
    return normalize_pakistani_mobile(value)


def _identity_number(value: str, _today: date) -> str:
    if not value:
        return ""
    digits = re.sub(r"\D", "", value)
    if len(digits) != _IDENTITY_DIGITS:
        raise ValidationError(
            _("Enter the 13-digit number, for example 35202-1234567-1."), code="invalid_identity"
        )
    return f"{digits[:5]}-{digits[5:12]}-{digits[12]}"


def _past_date(value: str, today: date) -> str:
    if not value:
        return ""
    for date_format in _DATE_FORMATS:
        try:
            parsed = datetime.strptime(value, date_format).replace(tzinfo=UTC).date()
        except ValueError:
            continue
        if parsed > today:
            raise ValidationError(_("This date is in the future."), code="future_date")
        return parsed.isoformat()
    raise ValidationError(
        _("Write the date as day/month/year, for example 25/03/2015."), code="invalid_date"
    )


def _gender(value: str, _today: date) -> str:
    if not value:
        return ""
    gender = _GENDERS.get(value.casefold())
    if gender is None:
        raise ValidationError(_("Use male or female."), code="invalid_gender")
    return gender


_FIELD_RULES: dict[str, Callable[[str, date], str]] = {
    "student_name": _required_text("student_name"),
    "father_name": _required_text("father_name"),
    "father_phone": _phone,
    "admission_number": _optional_text("admission_number"),
    "date_of_birth": _past_date,
    "admission_date": _past_date,
    "gender": _gender,
    "form_b_number": _identity_number,
    "father_cnic": _identity_number,
    "address": _optional_text("address"),
}


def _check_class(
    result: RowResult, raw: Mapping[str, str], by_key: Mapping[str, ClassOption]
) -> None:
    class_name = raw.get("class_name", "")
    if not class_name:
        result.errors["class_name"] = _("This is required.")
        return
    option = by_key.get(class_key(class_name))
    if option is None:
        result.errors["class_name"] = _("This class is not set up for the campus.")
        return
    result.values["class_name"] = option.name
    section = raw.get("section_name", "")
    if not section:
        if len(option.sections) == 1:
            result.values["section_name"] = option.sections[0]
        else:
            result.errors["section_name"] = _("Choose a section for this class.")
        return
    matched = next(
        (name for name in option.sections if name.casefold() == section.casefold()), None
    )
    if matched is None:
        result.errors["section_name"] = _("This section does not exist in the class.")
        return
    result.values["section_name"] = matched


def _check_duplicate_admission(result: RowResult, seen: dict[str, int]) -> None:
    number = result.values.get("admission_number")
    if not number:
        return
    key = number.casefold()
    if key in seen:
        result.errors["admission_number"] = _(
            "This admission number is already used on row %(row)s."
        ) % {"row": seen[key]}
        return
    seen[key] = result.row_number


def _canonical_word(word: str) -> str:
    if word in _ROMAN:
        return _ROMAN[word]
    ordinal = _ORDINAL.match(word)
    return ordinal.group(1) if ordinal else word
