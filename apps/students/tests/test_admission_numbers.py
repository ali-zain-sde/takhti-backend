import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction

from apps.accounts.tests.factories import UserFactory
from apps.audit.models import AuditEvent
from apps.conftest import SwitchRole
from apps.students.models import AdmissionNumberChange, Student
from apps.students.services import change_admission_number
from apps.students.tests.factories import StudentFactory
from apps.tenancy.database import apply_database_scope

pytestmark = pytest.mark.django_db


def test_changing_the_number_keeps_history_and_audits() -> None:
    student = StudentFactory.create(admission_number="A-1")
    actor = UserFactory.create()

    changed = change_admission_number(
        student=student, admission_number=" 2026-014 ", reason=" New series ", actor=actor
    )

    assert changed.admission_number == "2026-014"
    assert Student.unscoped.get(pk=student.pk).admission_number == "2026-014"
    change = AdmissionNumberChange.unscoped.get()
    assert (change.previous_number, change.new_number, change.reason, change.changed_by) == (
        "A-1",
        "2026-014",
        "New series",
        actor,
    )
    event = AuditEvent.unscoped.get()
    assert (event.action, event.changes) == (
        "student.admission_number_changed",
        {"admission_number": ["A-1", "2026-014"]},
    )


def test_first_number_records_a_blank_previous_number() -> None:
    student = StudentFactory.create(admission_number="")

    change_admission_number(student=student, admission_number="A-9")

    assert AdmissionNumberChange.unscoped.get().previous_number == ""


def test_same_number_changes_nothing() -> None:
    student = StudentFactory.create(admission_number="A-1")

    change_admission_number(student=student, admission_number=" A-1 ")

    assert not AdmissionNumberChange.unscoped.exists()
    assert not AuditEvent.unscoped.exists()


def test_case_only_correction_is_allowed() -> None:
    student = StudentFactory.create(admission_number="a-1")

    change_admission_number(student=student, admission_number="A-1")

    assert Student.unscoped.get(pk=student.pk).admission_number == "A-1"


def test_number_used_by_another_student_is_rejected_ignoring_case() -> None:
    taken = StudentFactory.create(admission_number="A-1")
    student = StudentFactory.create(organisation=taken.organisation, admission_number="A-2")

    with pytest.raises(ValidationError) as caught:
        change_admission_number(student=student, admission_number="a-1")

    assert caught.value.message_dict == {
        "admission_number": ["This admission number is already in use."]
    }
    assert not AdmissionNumberChange.unscoped.exists()


def test_another_school_may_use_the_same_number() -> None:
    StudentFactory.create(admission_number="A-1")
    student = StudentFactory.create(admission_number="A-2")

    change_admission_number(student=student, admission_number="A-1")

    assert Student.unscoped.get(pk=student.pk).admission_number == "A-1"


@pytest.mark.parametrize("number", ["", "   ", "x" * 21])
def test_blank_or_long_numbers_are_rejected(number: str) -> None:
    student = StudentFactory.create(admission_number="A-1")

    with pytest.raises(ValidationError) as caught:
        change_admission_number(student=student, admission_number=number)

    assert "admission_number" in caught.value.message_dict
    assert Student.unscoped.get(pk=student.pk).admission_number == "A-1"


def test_history_cannot_be_edited_or_deleted() -> None:
    student = StudentFactory.create(admission_number="A-1")
    change_admission_number(student=student, admission_number="A-2")
    history = AdmissionNumberChange.unscoped.all()

    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        history.update(reason="rewritten")
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        history.delete()


def test_history_is_isolated(as_application_role: SwitchRole) -> None:
    own = StudentFactory.create(admission_number="A-1")
    other = StudentFactory.create(admission_number="B-1")
    change_admission_number(student=own, admission_number="A-2")
    change_admission_number(student=other, admission_number="B-2")
    as_application_role()

    apply_database_scope(user_id=None, organisation_id=own.organisation_id)

    assert list(AdmissionNumberChange.unscoped.values_list("new_number", flat=True)) == ["A-2"]
