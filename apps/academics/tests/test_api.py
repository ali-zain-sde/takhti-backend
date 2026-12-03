from datetime import date

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.models import AcademicSession
from apps.academics.tests.factories import AcademicSessionFactory
from apps.accounts.models import Role, User
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import AuditEvent
from apps.tenancy.models import Organisation
from apps.tenancy.tests.factories import OrganisationFactory

pytestmark = pytest.mark.django_db

SESSIONS_URL = reverse("academics:sessions")


def signed_in(role: Role, organisation: Organisation | None = None) -> tuple[APIClient, User]:
    membership = MembershipFactory.create(
        role=role, organisation=organisation or OrganisationFactory.create()
    )
    client = APIClient()
    client.force_login(membership.user)
    return client, membership.user


def activate_url(session: AcademicSession) -> str:
    return reverse("academics:session-activate", args=[session.pk])


def add_sessions(organisation: Organisation, years: range) -> list[AcademicSession]:
    return [
        AcademicSessionFactory.create(
            organisation=organisation,
            name=f"{year}-{(year + 1) % 100:02d}",
            starts_on=date(year, 4, 1),
            ends_on=date(year + 1, 3, 31),
        )
        for year in years
    ]


def test_members_list_their_schools_sessions_newest_first() -> None:
    organisation = OrganisationFactory.create()
    add_sessions(organisation, range(2024, 2027))
    add_sessions(OrganisationFactory.create(), range(2020, 2022))
    client, _ = signed_in(Role.TEACHER, organisation)

    response = client.get(SESSIONS_URL)

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert [item["name"] for item in body["results"]] == ["2026-27", "2025-26", "2024-25"]
    assert body["next"] is None
    assert set(body["results"][0]) == {"id", "name", "starts_on", "ends_on", "is_current"}


def test_list_pages_with_a_cursor() -> None:
    organisation = OrganisationFactory.create()
    add_sessions(organisation, range(2020, 2025))
    client, _ = signed_in(Role.TEACHER, organisation)

    first = client.get(SESSIONS_URL, {"page_size": 2}).json()
    second = client.get(first["next"]).json()

    assert [item["name"] for item in first["results"]] == ["2024-25", "2023-24"]
    assert [item["name"] for item in second["results"]] == ["2022-23", "2021-22"]


def test_list_query_count_does_not_grow_with_sessions() -> None:
    def count(sessions: int) -> int:
        organisation = OrganisationFactory.create()
        add_sessions(organisation, range(2000, 2000 + sessions))
        client, _ = signed_in(Role.OWNER, organisation)
        with CaptureQueriesContext(connection) as queries:
            client.get(SESSIONS_URL)
        return len(queries)

    assert count(1) == count(10)


def test_school_managers_create_sessions() -> None:
    client, user = signed_in(Role.ADMIN)

    response = client.post(
        SESSIONS_URL, {"starts_on": "2026-04-01", "ends_on": "2027-03-31", "make_current": True}
    )

    assert response.status_code == status.HTTP_201_CREATED
    assert response.json() | {"id": None} == {
        "id": None,
        "name": "2026-27",
        "starts_on": "2026-04-01",
        "ends_on": "2027-03-31",
        "is_current": True,
    }
    assert set(AuditEvent.unscoped.values_list("actor", flat=True)) == {user.pk}


@pytest.mark.parametrize("role", [Role.TEACHER, Role.ACCOUNTANT])
def test_other_roles_cannot_create_sessions(role: Role) -> None:
    client, _ = signed_in(role)

    response = client.post(SESSIONS_URL, {"starts_on": "2026-04-01", "ends_on": "2027-03-31"})

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json()["error"]["code"] == "role_required"


def test_invalid_sessions_are_reported_per_field() -> None:
    client, _ = signed_in(Role.OWNER)

    response = client.post(SESSIONS_URL, {"starts_on": "2027-03-31", "ends_on": "2026-04-01"})

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["field_errors"] == {
        "ends_on": ["A session must end after it starts."]
    }


def test_overlapping_sessions_are_rejected() -> None:
    existing = AcademicSessionFactory.create()
    client, _ = signed_in(Role.OWNER, existing.organisation)

    response = client.post(
        SESSIONS_URL, {"name": "Autumn", "starts_on": "2026-10-01", "ends_on": "2027-09-30"}
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["field_errors"] == {
        "non_field_errors": ["This session overlaps another session."]
    }


def test_school_managers_activate_a_session() -> None:
    session = AcademicSessionFactory.create()
    client, _ = signed_in(Role.OWNER, session.organisation)

    response = client.post(activate_url(session))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["is_current"] is True


def test_sessions_of_other_schools_cannot_be_activated() -> None:
    foreign = AcademicSessionFactory.create()
    client, _ = signed_in(Role.OWNER)

    response = client.post(activate_url(foreign))

    assert response.status_code == status.HTTP_404_NOT_FOUND
    foreign.refresh_from_db()
    assert not foreign.is_current


def test_sessions_require_a_signed_in_member_with_a_tenant() -> None:
    assert APIClient().get(SESSIONS_URL).status_code == status.HTTP_401_UNAUTHORIZED

    client, user = signed_in(Role.OWNER)
    MembershipFactory.create(user=user, role=Role.OWNER)
    response = client.get(SESSIONS_URL)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["code"] == "organisation_required"
