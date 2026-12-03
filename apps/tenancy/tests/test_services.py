import pytest
from django.core.exceptions import ValidationError

from apps.audit.models import AuditEvent
from apps.tenancy.models import Province
from apps.tenancy.services import (
    available_campus_slug,
    create_campus,
    create_organisation,
    rename_organisation,
    update_campus,
)
from apps.tenancy.tests.factories import CampusFactory, OrganisationFactory

pytestmark = pytest.mark.django_db


def test_create_organisation_persists_a_trimmed_active_organisation() -> None:
    organisation = create_organisation(name="  City Grammar School  ", slug="city-grammar")

    organisation.refresh_from_db()
    assert organisation.name == "City Grammar School"
    assert organisation.slug == "city-grammar"
    assert organisation.is_active
    assert organisation.id.version == 7


def test_create_organisation_rejects_malformed_slug() -> None:
    with pytest.raises(ValidationError) as error:
        create_organisation(name="City Grammar", slug="City Grammar")

    assert "slug" in error.value.message_dict


def test_create_organisation_rejects_blank_name() -> None:
    with pytest.raises(ValidationError) as error:
        create_organisation(name="   ", slug="city-grammar")

    assert "name" in error.value.message_dict


def test_create_organisation_rejects_duplicate_slug() -> None:
    OrganisationFactory.create(slug="city-grammar")

    with pytest.raises(ValidationError) as error:
        create_organisation(name="City Grammar", slug="city-grammar")

    assert "slug" in error.value.message_dict


def test_create_campus_persists_a_campus_under_the_organisation() -> None:
    organisation = OrganisationFactory.create()

    campus = create_campus(
        organisation=organisation,
        name=" Model Town ",
        slug="model-town",
        province=Province.PUNJAB,
        city=" Lahore ",
    )

    campus.refresh_from_db()
    assert campus.organisation == organisation
    assert campus.name == "Model Town"
    assert campus.city == "Lahore"
    assert campus.province == Province.PUNJAB
    assert campus.is_active


def test_create_campus_rejects_duplicate_slug_within_organisation() -> None:
    existing = CampusFactory.create(slug="model-town")

    with pytest.raises(ValidationError):
        create_campus(
            organisation=existing.organisation,
            name="Model Town",
            slug="model-town",
            province=Province.PUNJAB,
            city="Lahore",
        )


def test_create_campus_rejects_inactive_organisation() -> None:
    organisation = OrganisationFactory.create(is_active=False)

    with pytest.raises(ValidationError) as error:
        create_campus(
            organisation=organisation,
            name="Model Town",
            slug="model-town",
            province=Province.PUNJAB,
            city="Lahore",
        )

    assert error.value.code == "organisation_inactive"


def test_rename_organisation_records_the_old_and_new_name() -> None:
    organisation = OrganisationFactory.create(name="Old Name")

    rename_organisation(organisation=organisation, name=" New Name ")

    organisation.refresh_from_db()
    assert organisation.name == "New Name"
    assert AuditEvent.unscoped.get().changes == {"name": ["Old Name", "New Name"]}


def test_rename_to_the_same_name_records_nothing() -> None:
    organisation = OrganisationFactory.create(name="Same")

    rename_organisation(organisation=organisation, name="Same")

    assert not AuditEvent.unscoped.exists()


def test_update_campus_records_only_changed_fields() -> None:
    campus = CampusFactory.create(name="Main", city="Lahore")

    update_campus(campus=campus, name="Main", province=Province.PUNJAB, city="Kasur")

    campus.refresh_from_db()
    assert campus.city == "Kasur"
    event = AuditEvent.unscoped.get()
    assert event.action == "campus.updated"
    assert event.changes == {"city": ["Lahore", "Kasur"]}


@pytest.mark.parametrize(
    ("taken", "name", "expected"),
    [
        ([], "Model Town Campus", "model-town-campus"),
        (["main"], "Main", "main-2"),
        (["main", "main-2"], "Main", "main-3"),
        ([], "ماڈل ٹاؤن", "main"),
    ],
)
def test_available_campus_slug_is_unique_within_the_organisation(
    taken: list[str], name: str, expected: str
) -> None:
    organisation = OrganisationFactory.create()
    for slug in taken:
        CampusFactory.create(organisation=organisation, slug=slug)

    assert available_campus_slug(organisation=organisation, name=name) == expected
