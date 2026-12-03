import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import AcademicSession
from apps.academics.tests.factories import AcademicSessionFactory
from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import AuditEvent
from apps.tenancy.models import Campus, Organisation
from apps.tenancy.tests.factories import CampusFactory, OrganisationFactory

pytestmark = pytest.mark.django_db

PROFILE_URL = reverse("onboarding:school-profile")
PROFILE = {
    "school_name": "Beacon Grammar School",
    "campus_name": "Model Town Campus",
    "province": "punjab",
    "city": "Lahore",
    "session_starts_on": "2026-04-01",
    "session_ends_on": "2027-03-31",
}


def signed_in(organisation: Organisation, role: Role = Role.OWNER) -> APIClient:
    membership = MembershipFactory.create(organisation=organisation, role=role)
    client = APIClient()
    client.force_login(membership.user)
    return client


def test_new_school_profile_is_incomplete() -> None:
    organisation = OrganisationFactory.create(name="Beacon")

    response = signed_in(organisation, Role.TEACHER).get(PROFILE_URL)

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {
        "school_name": "Beacon",
        "campus": None,
        "session": None,
        "is_complete": False,
    }


def test_saving_the_profile_sets_up_campus_and_current_session() -> None:
    organisation = OrganisationFactory.create(name="Beacon")

    response = signed_in(organisation).put(PROFILE_URL, PROFILE)

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["school_name"] == "Beacon Grammar School"
    assert body["campus"] | {"id": None} == {
        "id": None,
        "name": "Model Town Campus",
        "province": "punjab",
        "city": "Lahore",
    }
    assert body["session"] | {"id": None} == {
        "id": None,
        "name": "2026-27",
        "starts_on": "2026-04-01",
        "ends_on": "2027-03-31",
        "is_current": True,
    }
    assert body["is_complete"] is True
    assert Campus.unscoped.get(organisation=organisation).slug == "model-town-campus"
    events = AuditEvent.unscoped.filter(organisation=organisation)
    assert sorted(events.values_list("action", flat=True)) == [
        "academic_session.activated",
        "academic_session.created",
        "campus.created",
        "organisation.updated",
    ]


def test_saving_again_updates_instead_of_duplicating() -> None:
    campus = CampusFactory.create(name="Main")
    AcademicSessionFactory.create(organisation=campus.organisation, is_current=True)

    response = signed_in(campus.organisation).put(
        PROFILE_URL, PROFILE | {"city": "Kasur", "session_starts_on": "2026-03-15"}
    )

    assert response.status_code == status.HTTP_200_OK
    assert Campus.unscoped.filter(organisation=campus.organisation).count() == 1
    assert AcademicSession.unscoped.filter(organisation=campus.organisation).count() == 1
    campus.refresh_from_db()
    assert campus.city == "Kasur"
    assert response.json()["session"]["starts_on"] == "2026-03-15"


def test_invalid_sessions_are_reported_on_the_form_fields() -> None:
    organisation = OrganisationFactory.create()

    response = signed_in(organisation).put(
        PROFILE_URL, PROFILE | {"session_starts_on": "2027-03-31", "session_ends_on": "2026-04-01"}
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["field_errors"] == {
        "session_ends_on": ["A session must end after it starts."]
    }
    assert not Campus.unscoped.filter(organisation=organisation).exists()


def test_blank_names_are_reported_on_the_form_fields() -> None:
    response = signed_in(OrganisationFactory.create()).put(
        PROFILE_URL, PROFILE | {"school_name": "", "province": "atlantis"}
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert set(response.json()["error"]["field_errors"]) == {"school_name", "province"}


@pytest.mark.parametrize("role", [Role.TEACHER, Role.ACCOUNTANT])
def test_only_school_managers_change_the_profile(role: Role) -> None:
    response = signed_in(OrganisationFactory.create(), role).put(PROFILE_URL, PROFILE)

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_profile_shows_only_the_current_school() -> None:
    own = CampusFactory.create(name="Own")
    CampusFactory.create(name="Other")
    AcademicSessionFactory.create(is_current=True)

    body = signed_in(own.organisation).get(PROFILE_URL).json()

    assert body["campus"]["name"] == "Own"
    assert body["session"] is None
