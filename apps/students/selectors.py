import re
from dataclasses import dataclass
from uuid import UUID

from django.db.models import Prefetch, Q, QuerySet

from apps.students.models import AdmissionNumberChange, Guardian, Student, StudentStatus

_NON_DIGITS = re.compile(r"\D")
_MIN_PHONE_DIGITS = 4


@dataclass(frozen=True, slots=True)
class StudentFilters:
    campus_id: UUID | None = None
    school_class_id: UUID | None = None
    section_id: UUID | None = None
    gender: str = ""
    search: str = ""
    status: str = StudentStatus.ENROLLED


def student_directory(*, filters: StudentFilters) -> QuerySet[Student]:
    students = Student.objects.select_related("section__school_class", "family").filter(
        status=filters.status
    )
    if filters.campus_id is not None:
        students = students.filter(campus_id=filters.campus_id)
    if filters.school_class_id is not None:
        students = students.filter(section__school_class_id=filters.school_class_id)
    if filters.section_id is not None:
        students = students.filter(section_id=filters.section_id)
    if filters.gender:
        students = students.filter(gender=filters.gender)
    if filters.search.strip():
        students = students.filter(_matching(filters.search.strip()))
    return students


def student_profiles(*, campus_id: UUID | None) -> QuerySet[Student]:
    students = Student.objects.select_related(
        "campus", "section__school_class", "family"
    ).prefetch_related(
        Prefetch("family__guardians", queryset=Guardian.objects.order_by("created_at")),
        Prefetch(
            "admission_number_changes",
            queryset=AdmissionNumberChange.objects.select_related("changed_by").order_by(
                "-created_at"
            ),
        ),
    )
    if campus_id is not None:
        students = students.filter(campus_id=campus_id)
    return students


def _matching(term: str) -> Q:
    condition = (
        Q(full_name__icontains=term)
        | Q(admission_number__icontains=term)
        | Q(family__father_name__icontains=term)
    )
    digits = _NON_DIGITS.sub("", term)
    if len(digits) >= _MIN_PHONE_DIGITS:
        condition |= Q(family__father_phone__contains=digits.removeprefix("0"))
    return condition
