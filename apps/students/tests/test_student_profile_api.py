from uuid import UUID

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.tests.factories import MembershipFactory
from apps.students.models import Student
from apps.students.services import change_admission_number
from apps.students.tests.factories import FamilyFactory, GuardianFactory, StudentFactory
from apps.tenancy.models import Campus, Organisation
from apps.tenancy.tests.factories import CampusFactory

pytestmark = pytest.mark.django_db


def signed_in(
    organisation: Organisation, role: Role = Role.OWNER, campus: Campus | None = None
) -> tuple[APIClient, User]:
    membership = MembershipFactory.create(organisation=organisation, role=role, campus=campus)
    client = APIClient()
    client.force_login(membership.user)
    return client, membership.user


def profile_url(student_id: UUID) -> str:
    return reverse("students:student-detail", args=[student_id])


def number_url(student_id: UUID) -> str:
    return reverse("students:student-admission-number", args=[student_id])


@pytest.fixture
def student() -> Student:
    family = FamilyFactory.create(
        father_name="Imran Khan",
        father_phone="+923001234567",
        father_cnic="35202-1234567-1",
        address="Model Town",
    )
    return StudentFactory.create(
        family=family,
        section__school_class__campus__organisation=family.organisation,
        full_name="Zara Khan",
        admission_number="A-17",
        form_b_number="35202-7654321-2",
    )


def test_profile_shows_student_family_guardians_and_history(student: Student) -> None:
    mother = GuardianFactory.create(
        family=student.family, full_name="Ayesha", phone="+923451234567"
    )
    client, owner = signed_in(student.organisation)
    change_admission_number(
        student=student, admission_number="2026-1", reason="New series", actor=owner
    )

    response = client.get(profile_url(student.pk))

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["full_name"] == "Zara Khan"
    assert body["admission_number"] == "2026-1"
    assert body["form_b_number"] == "35202-7654321-2"
    assert body["campus"] == {"id": str(student.campus_id), "name": student.campus.name}
    assert body["family"] == {
        "id": str(student.family_id),
        "father_name": "Imran Khan",
        "father_phone": "+923001234567",
        "father_cnic": "35202-1234567-1",
        "father_occupation": "",
        "address": "Model Town",
        "guardians": [
            {
                "id": str(mother.pk),
                "relation": "mother",
                "full_name": "Ayesha",
                "phone": "+923451234567",
                "receives_messages": True,
            }
        ],
    }
    [change] = body["admission_number_history"]
    assert {
        key: change[key] for key in ("previous_number", "new_number", "reason", "changed_by")
    } == {
        "previous_number": "A-17",
        "new_number": "2026-1",
        "reason": "New series",
        "changed_by": owner.full_name,
    }


def test_teachers_see_identity_numbers_masked(student: Student) -> None:
    client, _ = signed_in(student.organisation, Role.TEACHER)

    body = client.get(profile_url(student.pk)).json()

    assert body["form_b_number"] == "*****-*******-2"
    assert body["family"]["father_cnic"] == "*****-*******-1"


def test_other_schools_and_campuses_get_not_found(student: Student) -> None:
    other_school, _ = signed_in(StudentFactory.create().organisation)
    other_campus = CampusFactory.create(organisation=student.organisation)
    campus_teacher, _ = signed_in(student.organisation, Role.TEACHER, campus=other_campus)

    assert other_school.get(profile_url(student.pk)).status_code == status.HTTP_404_NOT_FOUND
    assert campus_teacher.get(profile_url(student.pk)).status_code == status.HTTP_404_NOT_FOUND


def test_profile_query_count_is_fixed(student: Student) -> None:
    client, owner = signed_in(student.organisation)

    def count() -> int:
        with CaptureQueriesContext(connection) as queries:
            client.get(profile_url(student.pk))
        return len(queries)

    before = count()
    GuardianFactory.create_batch(3, family=student.family, relation="other")
    for number in ("B-1", "B-2", "B-3"):
        change_admission_number(student=student, admission_number=number, actor=owner)

    assert count() == before


def test_owner_changes_the_admission_number(student: Student) -> None:
    client, _ = signed_in(student.organisation)

    response = client.put(
        number_url(student.pk), {"admission_number": " 2026-5 ", "reason": "Typo"}, format="json"
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["admission_number"] == "2026-5"
    assert response.json()["admission_number_history"][0]["reason"] == "Typo"


def test_taken_number_returns_a_field_error(student: Student) -> None:
    StudentFactory.create(organisation=student.organisation, admission_number="B-1")
    client, _ = signed_in(student.organisation)

    response = client.put(number_url(student.pk), {"admission_number": "b-1"}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "admission_number" in response.json()["error"]["field_errors"]


def test_teachers_cannot_change_admission_numbers(student: Student) -> None:
    client, _ = signed_in(student.organisation, Role.TEACHER)

    response = client.put(number_url(student.pk), {"admission_number": "X-1"}, format="json")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert Student.unscoped.get(pk=student.pk).admission_number == "A-17"


def test_unknown_student_is_not_found(student: Student) -> None:
    client, _ = signed_in(student.organisation)

    assert client.get(profile_url(UUID(int=1))).status_code == status.HTTP_404_NOT_FOUND
