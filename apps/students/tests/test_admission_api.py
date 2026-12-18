from datetime import date

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import Section
from apps.academics.tests.factories import SectionFactory
from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.students.models import Student, StudentStatus
from apps.students.tests.factories import StudentFactory
from apps.tenancy.models import Campus, Organisation
from apps.tenancy.tests.factories import CampusFactory

pytestmark = pytest.mark.django_db

STUDENTS_URL = reverse("students:students")


def signed_in(
    organisation: Organisation, role: Role = Role.ADMIN, campus: Campus | None = None
) -> APIClient:
    membership = MembershipFactory.create(organisation=organisation, role=role, campus=campus)
    client = APIClient()
    client.force_login(membership.user)
    return client


def withdrawal_url(student: Student) -> str:
    return reverse("students:student-withdrawal", args=[student.pk])


@pytest.fixture
def section() -> Section:
    return SectionFactory.create(name="A", school_class__name="Class 3")


def admission(section: Section, **overrides: str) -> dict[str, str]:
    return {
        "full_name": "Zara Khan",
        "section": str(section.pk),
        "gender": "female",
        "date_of_birth": "2018-03-25",
        "admission_number": "2026-14",
        "father_phone": "0300-1234567",
        "father_name": "Imran Khan",
        "father_occupation": "Trader",
        **overrides,
    }


def test_admin_admits_a_student(section: Section) -> None:
    response = signed_in(section.organisation).post(STUDENTS_URL, admission(section), format="json")

    assert response.status_code == status.HTTP_201_CREATED
    body = response.json()
    assert body["full_name"] == "Zara Khan"
    assert body["status"] == "enrolled"
    assert body["school_class"]["name"] == "Class 3"
    assert body["family"]["father_phone"] == "+923001234567"
    assert body["family"]["father_occupation"] == "Trader"
    assert Student.unscoped.filter(admission_number="2026-14").exists()


def test_missing_and_invalid_fields_come_back_as_field_errors(section: Section) -> None:
    response = signed_in(section.organisation).post(
        STUDENTS_URL,
        admission(section, full_name="", father_phone="123", date_of_birth="2099-01-01"),
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "full_name" in response.json()["error"]["field_errors"]


@pytest.mark.parametrize(
    ("field", "value"),
    [("father_phone", "123"), ("date_of_birth", "2099-01-01"), ("form_b_number", "123")],
)
def test_business_rules_map_to_fields(section: Section, field: str, value: str) -> None:
    response = signed_in(section.organisation).post(
        STUDENTS_URL, admission(section, **{field: value}), format="json"
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert field in response.json()["error"]["field_errors"]


def test_section_from_another_campus_is_rejected_for_campus_staff(section: Section) -> None:
    other_campus = CampusFactory.create(organisation=section.organisation)
    client = signed_in(section.organisation, campus=other_campus)

    response = client.post(STUDENTS_URL, admission(section), format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "section" in response.json()["error"]["field_errors"]


def test_teachers_cannot_admit(section: Section) -> None:
    response = signed_in(section.organisation, Role.TEACHER).post(
        STUDENTS_URL, admission(section), format="json"
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert not Student.unscoped.exists()


def test_withdrawal_moves_the_student_out_of_the_default_list(section: Section) -> None:
    student = StudentFactory.create(section=section, admission_date=date(2026, 4, 1))
    client = signed_in(section.organisation)

    response = client.post(
        withdrawal_url(student),
        {"withdrawn_on": "2026-11-30", "reason": "Moved to Karachi"},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["status"] == "withdrawn"
    assert response.json()["withdrawal_reason"] == "Moved to Karachi"
    assert client.get(STUDENTS_URL).json()["results"] == []
    withdrawn = client.get(STUDENTS_URL, {"status": "withdrawn"}).json()["results"]
    assert [row["id"] for row in withdrawn] == [str(student.pk)]


def test_withdrawing_twice_is_a_validation_error(section: Section) -> None:
    student = StudentFactory.create(section=section)
    client = signed_in(section.organisation)
    client.post(withdrawal_url(student), {"withdrawn_on": "2026-11-30"}, format="json")

    response = client.post(withdrawal_url(student), {"withdrawn_on": "2026-11-30"}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert Student.unscoped.get(pk=student.pk).status == StudentStatus.WITHDRAWN


def test_teachers_cannot_withdraw(section: Section) -> None:
    student = StudentFactory.create(section=section)

    response = signed_in(section.organisation, Role.TEACHER).post(
        withdrawal_url(student), {"withdrawn_on": "2026-11-30"}, format="json"
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
