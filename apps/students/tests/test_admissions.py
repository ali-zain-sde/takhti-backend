from dataclasses import replace
from datetime import date, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.academics.models import Section
from apps.academics.tests.factories import SectionFactory
from apps.accounts.tests.factories import UserFactory
from apps.audit.models import AuditEvent
from apps.students.models import Family, Student, StudentStatus
from apps.students.services import (
    AdmissionDetails,
    FamilyDetails,
    admit_student,
    withdraw_student,
)
from apps.students.tests.factories import FamilyFactory, StudentFactory
from apps.tenancy.tests.factories import CampusFactory

pytestmark = pytest.mark.django_db

FATHER = FamilyDetails(father_phone="0300 1234567", father_name="Imran Khan")


@pytest.fixture
def section() -> Section:
    return SectionFactory.create()


def admit(
    section: Section,
    family: FamilyDetails = FATHER,
    admission_number: str = "",
    admission_date: date | None = None,
    date_of_birth: date | None = None,
) -> Student:
    return admit_student(
        organisation=section.organisation,
        admission=AdmissionDetails(
            full_name="Zara Khan",
            section=section,
            admission_number=admission_number,
            admission_date=admission_date,
            date_of_birth=date_of_birth,
        ),
        family=family,
    )


def test_admission_creates_the_family_and_records_the_register(section: Section) -> None:
    actor = UserFactory.create()

    student = admit_student(
        organisation=section.organisation,
        admission=AdmissionDetails(
            full_name=" Zara Khan ",
            section=section,
            gender="female",
            date_of_birth=date(2015, 3, 25),
            admission_date=date(2026, 4, 1),
            admission_number="2026-1",
            form_b_number="3520276543212",
            religion="Islam",
            previous_school="City School",
        ),
        family=replace(FATHER, father_cnic="3520212345671", father_occupation="Trader"),
        actor=actor,
    )

    assert (student.full_name, student.campus_id, student.status) == (
        "Zara Khan",
        section.school_class.campus_id,
        StudentStatus.ENROLLED,
    )
    assert student.form_b_number == "35202-7654321-2"
    family = Family.unscoped.get()
    assert (family.father_phone, family.father_occupation) == ("+923001234567", "Trader")
    events = dict(AuditEvent.unscoped.values_list("action", "changes"))
    assert set(events) == {"family.created", "student.admitted"}
    assert events["student.admitted"]["form_b_number"] == [None, "*****-*******-2"]
    assert events["student.admitted"]["section"] == [None, str(section.pk)]


def test_admission_date_defaults_to_today(section: Section) -> None:
    assert admit(section).admission_date == timezone.localdate()


def test_sibling_joins_the_existing_family_and_fills_its_gaps(section: Section) -> None:
    family = FamilyFactory.create(
        organisation=section.organisation,
        father_phone="+923001234567",
        father_name="Imran Khan",
        address="Model Town",
    )

    student = admit(
        section,
        family=replace(
            FATHER, father_name="Imran", father_occupation="Trader", address="Elsewhere"
        ),
    )

    family.refresh_from_db()
    assert student.family_id == family.pk
    assert (family.father_name, family.father_occupation, family.address) == (
        "Imran Khan",
        "Trader",
        "Model Town",
    )
    assert Family.unscoped.count() == 1


def test_invalid_father_phone_is_a_field_error(section: Section) -> None:
    with pytest.raises(ValidationError) as caught:
        admit(section, family=replace(FATHER, father_phone="12345"))

    assert "father_phone" in caught.value.message_dict
    assert not Student.unscoped.exists()


def test_taken_admission_number_is_rejected(section: Section) -> None:
    StudentFactory.create(section=section, admission_number="2026-1")

    with pytest.raises(ValidationError) as caught:
        admit(section, admission_number="2026-1")

    assert "admission_number" in caught.value.message_dict


@pytest.mark.parametrize("field", ["date_of_birth", "admission_date"])
def test_future_dates_are_rejected(section: Section, field: str) -> None:
    tomorrow = timezone.localdate() + timedelta(days=1)

    with pytest.raises(ValidationError) as caught:
        admit(
            section,
            date_of_birth=tomorrow if field == "date_of_birth" else None,
            admission_date=tomorrow if field == "admission_date" else None,
        )

    assert caught.value.message_dict[field] == ["This date is in the future."]
    assert not Student.unscoped.exists()


def test_section_from_another_school_is_rejected(section: Section) -> None:
    with pytest.raises(ValidationError) as caught:
        admit_student(
            organisation=CampusFactory.create().organisation,
            admission=AdmissionDetails(full_name="Zara", section=section),
            family=FATHER,
        )

    assert "section" in caught.value.message_dict


def test_withdrawal_records_date_reason_and_audit(section: Section) -> None:
    student = admit(section, admission_date=date(2026, 4, 1))

    withdrawn = withdraw_student(
        student=student, withdrawn_on=date(2026, 11, 30), reason=" Moved to Karachi "
    )

    assert (withdrawn.status, withdrawn.withdrawn_on, withdrawn.withdrawal_reason) == (
        StudentStatus.WITHDRAWN,
        date(2026, 11, 30),
        "Moved to Karachi",
    )
    event = AuditEvent.unscoped.get(action="student.withdrawn")
    assert event.changes["withdrawn_on"] == [None, "2026-11-30"]


def test_withdrawal_cannot_precede_admission(section: Section) -> None:
    student = admit(section, admission_date=date(2026, 4, 1))

    with pytest.raises(ValidationError) as caught:
        withdraw_student(student=student, withdrawn_on=date(2026, 3, 31))

    assert "withdrawn_on" in caught.value.message_dict


def test_withdrawal_cannot_be_in_the_future(section: Section) -> None:
    student = admit(section)

    with pytest.raises(ValidationError) as caught:
        withdraw_student(student=student, withdrawn_on=timezone.localdate() + timedelta(days=1))

    assert "withdrawn_on" in caught.value.message_dict


def test_a_student_is_withdrawn_only_once(section: Section) -> None:
    student = admit(section)
    withdraw_student(student=student, withdrawn_on=timezone.localdate())

    with pytest.raises(ValidationError) as caught:
        withdraw_student(student=student, withdrawn_on=timezone.localdate())

    assert caught.value.code == "already_withdrawn"
