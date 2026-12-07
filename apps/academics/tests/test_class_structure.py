import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from rest_framework.exceptions import APIException
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.academics.models import SchoolClass, Section, Stage
from apps.academics.selectors import class_structure
from apps.academics.services import (
    add_section,
    create_class,
    delete_class,
    remove_section,
    rename_class,
    update_section,
)
from apps.academics.tests.factories import SchoolClassFactory, SectionFactory
from apps.audit.models import AuditEvent
from apps.conftest import SwitchRole
from apps.tenancy.api.request import current_campus
from apps.tenancy.context import Tenant, tenant_context
from apps.tenancy.database import apply_database_scope
from apps.tenancy.resolution import TenantResolution, attach_resolution
from apps.tenancy.tests.factories import CampusFactory, OrganisationFactory

pytestmark = pytest.mark.django_db


def actions() -> list[str]:
    return list(AuditEvent.unscoped.order_by("occurred_at").values_list("action", flat=True))


def test_create_class_appends_after_existing_classes() -> None:
    campus = CampusFactory.create()
    first = create_class(campus=campus, name=" Class 1 ", stage=Stage.PRIMARY)
    second = create_class(campus=campus, name="Class 2", stage=Stage.PRIMARY)

    assert first.name == "Class 1"
    assert first.organisation_id == campus.organisation_id
    assert second.position > first.position
    assert actions() == ["class.created", "class.created"]


def test_class_names_are_unique_per_campus() -> None:
    campus = CampusFactory.create()
    create_class(campus=campus, name="Class 1", stage=Stage.PRIMARY)

    with pytest.raises(ValidationError, match="already has a class"):
        create_class(campus=campus, name="Class 1", stage=Stage.PRIMARY)

    create_class(campus=CampusFactory.create(), name="Class 1", stage=Stage.PRIMARY)


def test_class_campus_must_belong_to_its_organisation() -> None:
    school_class = SchoolClassFactory.build(
        campus=CampusFactory.create(), organisation=OrganisationFactory.create()
    )

    with pytest.raises(ValidationError) as error:
        school_class.full_clean()

    assert "campus" in error.value.message_dict


def test_rename_class_records_only_real_changes() -> None:
    school_class = SchoolClassFactory.create(name="Class 1")

    rename_class(school_class=school_class, name="Class 1")
    rename_class(school_class=school_class, name="Grade 1")

    assert AuditEvent.unscoped.get().changes == {"name": ["Class 1", "Grade 1"]}


def test_deleting_a_class_removes_its_sections_and_is_recorded() -> None:
    section = SectionFactory.create(name="A")
    school_class = section.school_class

    delete_class(school_class=school_class)

    assert not SchoolClass.unscoped.exists()
    assert not Section.unscoped.exists()
    event = AuditEvent.unscoped.get()
    assert event.action == "class.deleted"
    assert event.changes == {"name": [school_class.name, None], "sections": [["A"], None]}


def test_new_sections_take_the_next_free_letter() -> None:
    school_class = SchoolClassFactory.create()
    add_section(school_class=school_class)
    add_section(school_class=school_class, name="Rose")
    add_section(school_class=school_class)

    names = list(school_class.sections.order_by("created_at").values_list("name", flat=True))
    assert names == ["A", "Rose", "B"]


def test_letters_run_out_after_z() -> None:
    school_class = SchoolClassFactory.create()
    for _ in range(26):
        add_section(school_class=school_class)

    with pytest.raises(ValidationError) as error:
        add_section(school_class=school_class)

    assert "name" in error.value.message_dict


def test_section_names_are_unique_within_a_class() -> None:
    section = SectionFactory.create(name="A")

    with pytest.raises(ValidationError, match="already has a section"):
        add_section(school_class=section.school_class, name="A")


def test_update_section_changes_name_and_capacity() -> None:
    section = SectionFactory.create(name="A")

    update_section(section=section, name="Blue", capacity=35)

    section.refresh_from_db()
    assert (section.name, section.capacity) == ("Blue", 35)
    assert AuditEvent.unscoped.get().changes == {
        "name": ["A", "Blue"],
        "capacity": [None, 35],
    }


def test_section_capacity_must_be_positive() -> None:
    section = SectionFactory.create()

    with pytest.raises(IntegrityError), transaction.atomic():
        Section.unscoped.filter(pk=section.pk).update(capacity=0)


def test_remove_section_is_recorded() -> None:
    section = SectionFactory.create(name="B")

    remove_section(section=section)

    assert not Section.unscoped.exists()
    assert AuditEvent.unscoped.get().changes["name"] == ["B", None]


def test_structure_lists_classes_in_order_with_sections() -> None:
    campus = CampusFactory.create()
    later = SchoolClassFactory.create(campus=campus, name="Class 2", position=20)
    earlier = SchoolClassFactory.create(campus=campus, name="Class 1", position=10)
    SectionFactory.create(school_class=earlier, name="B")
    SectionFactory.create(school_class=earlier, name="A")
    SchoolClassFactory.create()

    with tenant_context(Tenant(organisation_id=campus.organisation_id)):
        classes = list(class_structure(campus=campus))

    assert classes == [earlier, later]
    assert [section.name for section in classes[0].sections.all()] == ["A", "B"]


def test_class_structure_is_isolated_by_row_level_security(
    as_application_role: SwitchRole,
) -> None:
    own = SectionFactory.create()
    other = SectionFactory.create()
    as_application_role()

    apply_database_scope(user_id=None, organisation_id=own.organisation_id)

    assert list(Section.unscoped.values_list("pk", flat=True)) == [own.pk]
    assert list(SchoolClass.unscoped.values_list("pk", flat=True)) == [own.school_class_id]
    with pytest.raises(DatabaseError), transaction.atomic():
        Section.unscoped.create(
            organisation_id=other.organisation_id, school_class=other.school_class, name="X"
        )


def request_for(tenant: Tenant) -> Request:
    django_request = APIRequestFactory().get("/")
    attach_resolution(django_request, TenantResolution(tenant=tenant))
    return Request(django_request)


def test_current_campus_uses_the_only_campus() -> None:
    campus = CampusFactory.create()
    CampusFactory.create(organisation=campus.organisation, is_active=False)
    tenant = Tenant(organisation_id=campus.organisation_id)

    with tenant_context(tenant):
        assert current_campus(request_for(tenant)) == campus


def test_current_campus_needs_a_choice_between_several() -> None:
    campus = CampusFactory.create()
    other = CampusFactory.create(organisation=campus.organisation)
    tenant = Tenant(organisation_id=campus.organisation_id)

    with tenant_context(tenant), pytest.raises(APIException) as error:
        current_campus(request_for(tenant))
    assert error.value.get_codes() == "campus_required"

    chosen = Tenant(organisation_id=campus.organisation_id, campus_id=other.pk)
    with tenant_context(chosen):
        assert current_campus(request_for(chosen)) == other


def test_current_campus_requires_a_campus_to_exist() -> None:
    tenant = Tenant(organisation_id=OrganisationFactory.create().pk)

    with tenant_context(tenant), pytest.raises(APIException):
        current_campus(request_for(tenant))
