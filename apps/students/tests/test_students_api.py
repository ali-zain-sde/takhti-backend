from uuid import UUID

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import Section
from apps.academics.tests.factories import SectionFactory
from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.students.models import Gender
from apps.students.tests.factories import FamilyFactory, StudentFactory
from apps.tenancy.models import Campus, Organisation
from apps.tenancy.tests.factories import CampusFactory

pytestmark = pytest.mark.django_db

STUDENTS_URL = reverse("students:students")


def signed_in(
    organisation: Organisation, role: Role = Role.TEACHER, campus: Campus | None = None
) -> APIClient:
    membership = MembershipFactory.create(organisation=organisation, role=role, campus=campus)
    client = APIClient()
    client.force_login(membership.user)
    return client


def listed_names(client: APIClient, **params: str) -> list[str]:
    response = client.get(STUDENTS_URL, params)
    assert response.status_code == status.HTTP_200_OK
    return [student["full_name"] for student in response.json()["results"]]


@pytest.fixture
def section() -> Section:
    return SectionFactory.create(name="A", school_class__name="Class 5")


def test_lists_students_alphabetically_with_class_and_family(section: Section) -> None:
    family = FamilyFactory.create(
        organisation=section.organisation, father_name="Imran", father_phone="+923001234567"
    )
    zara = StudentFactory.create(section=section, family=family, full_name="Zara")
    StudentFactory.create(section=section, full_name="Ahmed")

    response = signed_in(section.organisation).get(STUDENTS_URL)

    assert response.status_code == status.HTTP_200_OK
    results = response.json()["results"]
    assert [student["full_name"] for student in results] == ["Ahmed", "Zara"]
    assert results[1] == {
        "id": str(zara.pk),
        "full_name": "Zara",
        "admission_number": "",
        "gender": "",
        "date_of_birth": None,
        "admission_date": None,
        "status": "enrolled",
        "school_class": {"id": str(section.school_class_id), "name": "Class 5"},
        "section": {"id": str(section.pk), "name": "A"},
        "family": {"id": str(family.pk), "father_name": "Imran", "father_phone": "+923001234567"},
    }


def test_never_lists_another_school(section: Section) -> None:
    StudentFactory.create(section=section, full_name="Ours")
    StudentFactory.create(full_name="Theirs")

    assert listed_names(signed_in(section.organisation)) == ["Ours"]


def test_filters_by_class_section_and_gender(section: Section) -> None:
    sibling_section = SectionFactory.create(school_class=section.school_class, name="B")
    other_class = SectionFactory.create(
        school_class__campus=section.school_class.campus, organisation=section.organisation
    )
    StudentFactory.create(section=section, full_name="Ali", gender=Gender.MALE)
    StudentFactory.create(section=section, full_name="Sana", gender=Gender.FEMALE)
    StudentFactory.create(section=sibling_section, full_name="Bilal", gender=Gender.MALE)
    StudentFactory.create(section=other_class, full_name="Hina", gender=Gender.FEMALE)
    client = signed_in(section.organisation)

    assert listed_names(client, school_class=str(section.school_class_id)) == [
        "Ali",
        "Bilal",
        "Sana",
    ]
    assert listed_names(client, section=str(section.pk)) == ["Ali", "Sana"]
    assert listed_names(client, gender="female") == ["Hina", "Sana"]
    assert listed_names(client, section=str(section.pk), gender="male") == ["Ali"]


@pytest.mark.parametrize(
    ("search", "expected"),
    [
        ("zar", ["Zara Khan"]),
        ("A-17", ["Zara Khan"]),
        ("imran", ["Zara Khan"]),
        ("0300-1234567", ["Zara Khan"]),
        ("1234567", ["Zara Khan"]),
        ("khan", ["Omar Khan", "Zara Khan"]),
        ("nobody", []),
    ],
)
def test_searches_names_admission_numbers_and_father_phones(
    section: Section, search: str, expected: list[str]
) -> None:
    family = FamilyFactory.create(
        organisation=section.organisation, father_name="Imran", father_phone="+923001234567"
    )
    StudentFactory.create(
        section=section, family=family, full_name="Zara Khan", admission_number="A-17"
    )
    StudentFactory.create(section=section, full_name="Omar Khan")

    assert listed_names(signed_in(section.organisation), search=search) == expected


def test_campus_staff_see_only_their_campus(section: Section) -> None:
    other_campus = CampusFactory.create(organisation=section.organisation)
    StudentFactory.create(section=section, full_name="Here")
    StudentFactory.create(
        section=SectionFactory.create(
            school_class__campus=other_campus, organisation=section.organisation
        ),
        full_name="There",
    )

    campus_teacher = signed_in(section.organisation, campus=section.school_class.campus)
    owner = signed_in(section.organisation, Role.OWNER)

    assert listed_names(campus_teacher) == ["Here"]
    assert listed_names(owner) == ["Here", "There"]


@pytest.mark.parametrize(
    "params",
    [{"section": "not-a-uuid"}, {"gender": "other"}, {"search": "x" * 101}],
)
def test_rejects_invalid_filters(section: Section, params: dict[str, str]) -> None:
    response = signed_in(section.organisation).get(STUDENTS_URL, params)

    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_pages_with_a_cursor(section: Section) -> None:
    for name in ("Ali", "Bilal", "Hina"):
        StudentFactory.create(section=section, full_name=name)
    client = signed_in(section.organisation)

    first = client.get(STUDENTS_URL, {"page_size": "2"}).json()
    second = client.get(first["next"]).json()

    assert [student["full_name"] for student in first["results"]] == ["Ali", "Bilal"]
    assert [student["full_name"] for student in second["results"]] == ["Hina"]
    assert second["next"] is None


def test_query_count_does_not_grow_with_students(section: Section) -> None:
    client = signed_in(section.organisation)

    def count(students: int) -> int:
        StudentFactory.create_batch(students, section=section)
        with CaptureQueriesContext(connection) as queries:
            client.get(STUDENTS_URL)
        return len(queries)

    assert count(1) == count(10)


def test_requires_sign_in() -> None:
    response = APIClient().get(STUDENTS_URL)

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_unknown_section_filter_lists_nothing(section: Section) -> None:
    StudentFactory.create(section=section)

    assert listed_names(signed_in(section.organisation), section=str(UUID(int=1))) == []
