import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import SchoolClass, Section, Stage
from apps.academics.services import apply_class_presets
from apps.academics.tests.factories import SchoolClassFactory, SectionFactory
from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.tenancy.models import Campus
from apps.tenancy.tests.factories import CampusFactory

pytestmark = pytest.mark.django_db

STRUCTURE_URL = reverse("academics:class-structure")
PRESETS_URL = reverse("academics:class-presets")
CLASSES_URL = reverse("academics:classes")


def signed_in(campus: Campus, role: Role = Role.OWNER) -> APIClient:
    membership = MembershipFactory.create(organisation=campus.organisation, role=role)
    client = APIClient()
    client.force_login(membership.user)
    return client


def class_url(school_class: SchoolClass) -> str:
    return reverse("academics:class-detail", args=[school_class.pk])


def sections_url(school_class: SchoolClass) -> str:
    return reverse("academics:class-sections", args=[school_class.pk])


def section_url(section: Section) -> str:
    return reverse("academics:section-detail", args=[section.pk])


def test_members_read_the_campus_structure() -> None:
    section = SectionFactory.create(name="A")
    campus = section.school_class.campus

    response = signed_in(campus, Role.TEACHER).get(STRUCTURE_URL)

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {
        "campus": {"id": str(campus.pk), "name": campus.name},
        "classes": [
            {
                "id": str(section.school_class.pk),
                "name": section.school_class.name,
                "stage": "primary",
                "position": section.school_class.position,
                "sections": [{"id": str(section.pk), "name": "A", "capacity": None}],
                "subjects": [],
            }
        ],
    }


def test_structure_query_count_does_not_grow_with_classes() -> None:
    def count(stages: list[Stage]) -> int:
        campus = CampusFactory.create()
        apply_class_presets(
            campus=campus, stages=stages, sections_per_class=2, include_subjects=True
        )
        client = signed_in(campus)
        with CaptureQueriesContext(connection) as queries:
            client.get(STRUCTURE_URL)
        return len(queries)

    assert count([Stage.PRE_PRIMARY]) == count(list(Stage))


def test_school_managers_apply_presets() -> None:
    campus = CampusFactory.create()

    response = signed_in(campus).post(
        PRESETS_URL,
        {"stages": ["primary", "middle"], "sections_per_class": 2, "include_subjects": True},
    )

    assert response.status_code == status.HTTP_200_OK
    classes = response.json()["classes"]
    assert [item["name"] for item in classes] == [f"Class {number}" for number in range(1, 9)]
    assert [section["name"] for section in classes[0]["sections"]] == ["A", "B"]
    assert "Nazra Quran" in [subject["name"] for subject in classes[0]["subjects"]]


def test_preset_errors_are_reported_per_field() -> None:
    response = signed_in(CampusFactory.create()).post(
        PRESETS_URL, {"stages": [], "sections_per_class": 0}
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert set(response.json()["error"]["field_errors"]) == {"stages", "sections_per_class"}


def test_school_managers_add_rename_and_delete_classes() -> None:
    campus = CampusFactory.create()
    client = signed_in(campus, Role.ADMIN)

    created = client.post(CLASSES_URL, {"name": "Hifz", "stage": "primary"})
    school_class = SchoolClass.unscoped.get(pk=created.json()["id"])
    renamed = client.patch(class_url(school_class), {"name": "Hifz Class"})
    deleted = client.delete(class_url(school_class))

    assert created.status_code == status.HTTP_201_CREATED
    assert renamed.json()["name"] == "Hifz Class"
    assert deleted.status_code == status.HTTP_204_NO_CONTENT
    assert not SchoolClass.unscoped.exists()


def test_duplicate_class_names_are_rejected() -> None:
    school_class = SchoolClassFactory.create(name="Class 1")

    response = signed_in(school_class.campus).post(
        CLASSES_URL, {"name": "Class 1", "stage": "primary"}
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["field_errors"] == {
        "non_field_errors": ["This campus already has a class with this name."]
    }


def test_school_managers_add_update_and_remove_sections() -> None:
    school_class = SchoolClassFactory.create()
    client = signed_in(school_class.campus)

    first = client.post(sections_url(school_class), {})
    second = client.post(sections_url(school_class), {"name": "Rose"})
    section = Section.unscoped.get(pk=first.json()["id"])
    updated = client.patch(section_url(section), {"name": "Blue", "capacity": 30})
    removed = client.delete(section_url(section))

    assert first.json()["name"] == "A"
    assert second.json()["name"] == "Rose"
    assert updated.json() == {"id": str(section.pk), "name": "Blue", "capacity": 30}
    assert removed.status_code == status.HTTP_204_NO_CONTENT
    assert list(Section.unscoped.values_list("name", flat=True)) == ["Rose"]


def test_teachers_cannot_change_the_structure() -> None:
    section = SectionFactory.create()
    client = signed_in(section.school_class.campus, Role.TEACHER)

    responses = [
        client.post(PRESETS_URL, {"stages": ["primary"], "sections_per_class": 1}),
        client.post(CLASSES_URL, {"name": "New", "stage": "primary"}),
        client.delete(class_url(section.school_class)),
        client.post(sections_url(section.school_class), {}),
        client.delete(section_url(section)),
    ]

    assert {response.status_code for response in responses} == {status.HTTP_403_FORBIDDEN}


def test_classes_of_other_schools_are_not_found() -> None:
    foreign = SectionFactory.create()
    client = signed_in(CampusFactory.create())

    responses = [
        client.patch(class_url(foreign.school_class), {"name": "Taken"}),
        client.delete(class_url(foreign.school_class)),
        client.post(sections_url(foreign.school_class), {}),
        client.delete(section_url(foreign)),
    ]

    assert {response.status_code for response in responses} == {status.HTTP_404_NOT_FOUND}
    assert Section.unscoped.filter(pk=foreign.pk).exists()


def test_classes_of_another_campus_are_not_found() -> None:
    campus = CampusFactory.create()
    other_campus = CampusFactory.create(organisation=campus.organisation)
    foreign = SchoolClassFactory.create(campus=other_campus)
    client = signed_in(campus)

    response = client.delete(class_url(foreign), headers={"X-Campus": str(campus.pk)})

    assert response.status_code == status.HTTP_404_NOT_FOUND


def test_schools_with_several_campuses_must_pick_one() -> None:
    campus = CampusFactory.create()
    CampusFactory.create(organisation=campus.organisation)
    client = signed_in(campus)

    response = client.get(STRUCTURE_URL)
    chosen = client.get(STRUCTURE_URL, headers={"X-Campus": str(campus.pk)})

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["code"] == "campus_required"
    assert chosen.json()["campus"]["id"] == str(campus.pk)
