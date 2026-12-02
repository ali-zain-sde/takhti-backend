import pytest
from django.conf import settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import Role
from apps.accounts.services import grant_membership, revoke_membership
from apps.accounts.tests.factories import DEFAULT_PASSWORD, MembershipFactory, UserFactory
from apps.audit.models import AuditEvent
from apps.tenancy.models import Province
from apps.tenancy.services import create_campus, create_organisation
from apps.tenancy.tests.factories import CampusFactory, OrganisationFactory

pytestmark = pytest.mark.django_db


def only_event() -> AuditEvent:
    events = list(AuditEvent.unscoped.all())
    assert len(events) == 1
    return events[0]


def test_creating_an_organisation_is_recorded() -> None:
    actor = UserFactory.create()

    organisation = create_organisation(name="City Grammar", slug="city-grammar", actor=actor)

    event = only_event()
    assert event.action == "organisation.created"
    assert event.actor == actor
    assert event.organisation_id == organisation.pk
    assert event.target_id == organisation.pk
    assert event.changes == {"name": [None, "City Grammar"], "slug": [None, "city-grammar"]}


def test_creating_a_campus_is_recorded() -> None:
    organisation = OrganisationFactory.create()

    campus = create_campus(
        organisation=organisation,
        name="Model Town",
        slug="model-town",
        province=Province.PUNJAB,
        city="Lahore",
    )

    event = only_event()
    assert event.action == "campus.created"
    assert event.actor is None
    assert event.target_type == "tenancy.campus"
    assert event.target_id == campus.pk
    assert event.changes["province"] == [None, "punjab"]


def test_granting_access_is_recorded() -> None:
    campus = CampusFactory.create()
    user = UserFactory.create()
    actor = UserFactory.create()

    membership = grant_membership(
        user=user,
        organisation=campus.organisation,
        campus=campus,
        role=Role.TEACHER,
        actor=actor,
    )

    event = only_event()
    assert event.action == "membership.granted"
    assert event.actor == actor
    assert event.organisation_id == campus.organisation_id
    assert event.target_id == membership.pk
    assert event.changes == {
        "user": [None, str(user.pk)],
        "campus": [None, str(campus.pk)],
        "role": [None, "teacher"],
        "is_active": [None, True],
    }


def test_restoring_revoked_access_records_the_role_change() -> None:
    existing = MembershipFactory.create(role=Role.TEACHER, is_active=False)

    grant_membership(user=existing.user, organisation=existing.organisation, role=Role.ADMIN)

    changes = only_event().changes
    assert changes["role"] == ["teacher", "admin"]
    assert changes["is_active"] == [False, True]


def test_revoking_access_is_recorded() -> None:
    membership = MembershipFactory.create()
    actor = UserFactory.create()

    revoke_membership(membership=membership, actor=actor)

    event = only_event()
    assert event.action == "membership.revoked"
    assert event.actor == actor
    assert event.changes == {"is_active": [True, False]}


def test_sign_in_and_sign_out_are_recorded_with_the_request() -> None:
    user = UserFactory.create(phone="+923001234567")
    client = APIClient(enforce_csrf_checks=True)
    client.get(reverse("auth:csrf"))
    token = client.cookies[settings.CSRF_COOKIE_NAME].value

    client.post(
        reverse("auth:login"),
        {"phone": "03001234567", "password": DEFAULT_PASSWORD},
        headers={"X-CSRFToken": token, "X-Request-ID": "login-req-0001"},
    )
    client.post(
        reverse("auth:logout"),
        headers={"X-CSRFToken": client.cookies[settings.CSRF_COOKIE_NAME].value},
    )

    events = list(AuditEvent.unscoped.order_by("occurred_at"))
    assert [event.action for event in events] == ["user.logged_in", "user.logged_out"]
    assert all(event.actor == user and event.organisation_id is None for event in events)
    assert events[0].context["request_id"] == "login-req-0001"


def test_failed_sign_in_records_nothing() -> None:
    UserFactory.create(phone="+923001234567")
    client = APIClient()

    client.post(reverse("auth:login"), {"phone": "03001234567", "password": "wrong"})

    assert not AuditEvent.unscoped.exists()
