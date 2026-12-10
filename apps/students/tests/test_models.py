import pytest
from django.db import DatabaseError, IntegrityError, transaction

from apps.conftest import SwitchRole
from apps.students.models import Family, Student
from apps.students.tests.factories import FamilyFactory, StudentFactory
from apps.tenancy.database import apply_database_scope

pytestmark = pytest.mark.django_db


def test_one_family_per_father_phone_in_a_school() -> None:
    family = FamilyFactory.create(father_phone="+923001234567")

    with pytest.raises(IntegrityError), transaction.atomic():
        FamilyFactory.create(organisation=family.organisation, father_phone="+923001234567")

    FamilyFactory.create(father_phone="+923001234567")


def test_admission_numbers_are_unique_only_when_given() -> None:
    student = StudentFactory.create(admission_number="A-1")
    StudentFactory.create(organisation=student.organisation, admission_number="")
    StudentFactory.create(organisation=student.organisation, admission_number="")

    with pytest.raises(IntegrityError), transaction.atomic():
        Student.unscoped.filter(admission_number="").exclude(pk=student.pk).update(
            admission_number="A-1"
        )


def test_students_and_families_are_isolated(as_application_role: SwitchRole) -> None:
    own = StudentFactory.create()
    StudentFactory.create()
    as_application_role()

    apply_database_scope(user_id=None, organisation_id=own.organisation_id)

    assert list(Student.unscoped.values_list("pk", flat=True)) == [own.pk]
    assert list(Family.unscoped.values_list("pk", flat=True)) == [own.family_id]
    with pytest.raises(DatabaseError), transaction.atomic():
        FamilyFactory.create()
