import pytest
from django.db import DatabaseError, IntegrityError, transaction

from apps.accounts.tests.factories import MembershipFactory, UserFactory
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.conftest import SwitchRole
from apps.core.request_context import RequestContext, request_context
from apps.tenancy.context import Tenant, tenant_context
from apps.tenancy.database import apply_database_scope
from apps.tenancy.tests.factories import OrganisationFactory

pytestmark = pytest.mark.django_db


def test_record_event_captures_who_what_where_and_the_request() -> None:
    membership = MembershipFactory.create()
    actor = UserFactory.create()
    context = RequestContext(request_id="req-0001abcd", ip_address="203.0.113.9", user_agent="UA")

    with request_context(context):
        event = record_event(
            action="membership.granted",
            actor=actor,
            organisation_id=membership.organisation_id,
            target=membership,
            changes={"role": [None, "teacher"]},
        )

    event.refresh_from_db()
    assert event.action == "membership.granted"
    assert event.actor == actor
    assert event.organisation_id == membership.organisation_id
    assert event.target_type == "accounts.membership"
    assert event.target_id == membership.pk
    assert event.changes == {"role": [None, "teacher"]}
    assert event.context == {
        "request_id": "req-0001abcd",
        "user_agent": "UA",
        "ip_address": "203.0.113.9",
    }


def test_events_outside_a_request_have_no_request_context() -> None:
    event = record_event(action="organisation.created")

    assert event.context == {}
    assert event.target_type == ""
    assert event.target_id is None


def test_events_cannot_be_edited() -> None:
    event = record_event(action="user.logged_in")
    event.action = "user.logged_out"

    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        event.save()


def test_events_cannot_be_deleted() -> None:
    record_event(action="user.logged_in")

    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        AuditEvent.unscoped.all().delete()


@pytest.mark.parametrize("action", ["Membership.Granted", "granted", "membership.granted.twice"])
def test_actions_follow_the_subject_dot_verb_format(action: str) -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        record_event(action=action)


def test_targets_are_all_or_nothing() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        AuditEvent.unscoped.create(action="membership.granted", target_type="accounts.membership")


def test_scoped_manager_shows_only_the_current_organisation() -> None:
    own, other = OrganisationFactory.create_batch(2)
    mine = record_event(action="campus.created", organisation_id=own.pk)
    record_event(action="campus.created", organisation_id=other.pk)
    record_event(action="user.logged_in")

    with tenant_context(Tenant(organisation_id=own.pk)):
        assert list(AuditEvent.objects.all()) == [mine]


def test_policies_let_anyone_record_but_only_the_tenant_read(
    as_application_role: SwitchRole,
) -> None:
    own, other = OrganisationFactory.create_batch(2)
    foreign = record_event(action="campus.created", organisation_id=other.pk)
    as_application_role()

    record_event(action="user.logged_in")
    apply_database_scope(user_id=None, organisation_id=own.pk)
    mine = record_event(action="campus.created", organisation_id=own.pk)

    assert set(AuditEvent.unscoped.values_list("pk", flat=True)) == {mine.pk}
    assert not AuditEvent.unscoped.filter(pk=foreign.pk).exists()
    with pytest.raises(DatabaseError), transaction.atomic():
        record_event(action="campus.created", organisation_id=other.pk)
