from collections.abc import Callable

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Model

from apps.conftest import SwitchRole
from apps.students.models import Family, Guardian, GuardianRelation, Student
from apps.students.tests.factories import FamilyFactory, GuardianFactory, StudentFactory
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


def test_a_family_has_at_most_one_mother() -> None:
    mother = GuardianFactory.create()
    GuardianFactory.create(family=mother.family, relation=GuardianRelation.GRANDPARENT)

    with pytest.raises(IntegrityError), transaction.atomic():
        GuardianFactory.create(family=mother.family, relation=GuardianRelation.MOTHER)


def test_a_family_lists_each_contact_phone_once() -> None:
    mother = GuardianFactory.create(phone="+923451234567")

    with pytest.raises(IntegrityError), transaction.atomic():
        GuardianFactory.create(
            family=mother.family, relation=GuardianRelation.OTHER, phone="+923451234567"
        )

    GuardianFactory.create(phone="+923451234567")


@pytest.mark.parametrize(
    ("create", "field"),
    [
        (FamilyFactory.create, "father_cnic"),
        (StudentFactory.create, "form_b_number"),
        (GuardianFactory.create, "cnic"),
    ],
)
def test_identity_numbers_are_stored_dashed(create: Callable[[], Model], field: str) -> None:
    row = create()
    rows = type(row)._default_manager.filter(pk=row.pk)

    with pytest.raises(IntegrityError), transaction.atomic():
        rows.update(**{field: "3520212345671"})

    rows.update(**{field: "35202-1234567-1"})


def test_guardian_must_share_the_family_school() -> None:
    family = FamilyFactory.create()
    guardian = GuardianFactory.build(
        family=family, organisation=FamilyFactory.create().organisation
    )

    with pytest.raises(ValidationError) as caught:
        guardian.full_clean()

    assert "family" in caught.value.message_dict


def test_guardians_are_isolated(as_application_role: SwitchRole) -> None:
    own = GuardianFactory.create()
    other_family = GuardianFactory.create().family
    as_application_role()

    apply_database_scope(user_id=None, organisation_id=own.organisation_id)

    assert list(Guardian.unscoped.values_list("pk", flat=True)) == [own.pk]
    with pytest.raises(DatabaseError), transaction.atomic():
        GuardianFactory.create(family=other_family, relation=GuardianRelation.OTHER)
