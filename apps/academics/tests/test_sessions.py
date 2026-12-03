from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, transaction

from apps.academics.models import AcademicSession
from apps.academics.selectors import academic_sessions, current_academic_session
from apps.academics.services import (
    create_academic_session,
    make_session_current,
    session_name,
    update_academic_session,
)
from apps.academics.tests.factories import AcademicSessionFactory
from apps.accounts.tests.factories import UserFactory
from apps.audit.models import AuditEvent
from apps.conftest import SwitchRole
from apps.tenancy.context import Tenant, tenant_context
from apps.tenancy.database import apply_database_scope
from apps.tenancy.tests.factories import OrganisationFactory

pytestmark = pytest.mark.django_db

APRIL = date(2026, 4, 1)
MARCH = date(2027, 3, 31)


@pytest.mark.parametrize(
    ("starts_on", "ends_on", "expected"),
    [
        (date(2026, 4, 1), date(2027, 3, 31), "2026-27"),
        (date(2026, 8, 15), date(2027, 6, 30), "2026-27"),
        (date(2026, 1, 10), date(2026, 12, 20), "2026"),
        (date(2099, 4, 1), date(2100, 3, 31), "2099-00"),
    ],
)
def test_session_names_follow_school_convention(
    starts_on: date, ends_on: date, expected: str
) -> None:
    assert session_name(starts_on, ends_on) == expected


def test_create_session_names_it_and_records_the_change() -> None:
    organisation = OrganisationFactory.create()
    actor = UserFactory.create()

    session = create_academic_session(
        organisation=organisation, starts_on=APRIL, ends_on=MARCH, actor=actor
    )

    assert session.name == "2026-27"
    assert not session.is_current
    event = AuditEvent.unscoped.get()
    assert event.action == "academic_session.created"
    assert event.actor == actor
    assert event.changes == {
        "name": [None, "2026-27"],
        "starts_on": [None, "2026-04-01"],
        "ends_on": [None, "2027-03-31"],
    }


def test_create_session_can_make_it_current() -> None:
    previous = AcademicSessionFactory.create(
        starts_on=date(2025, 4, 1), ends_on=date(2026, 3, 31), name="2025-26", is_current=True
    )

    session = create_academic_session(
        organisation=previous.organisation, starts_on=APRIL, ends_on=MARCH, make_current=True
    )

    previous.refresh_from_db()
    assert session.is_current
    assert not previous.is_current
    assert list(AuditEvent.unscoped.order_by("occurred_at").values_list("action", flat=True)) == [
        "academic_session.created",
        "academic_session.activated",
    ]


@pytest.mark.parametrize(
    ("starts_on", "ends_on"),
    [
        (date(2026, 10, 1), date(2027, 9, 30)),
        (date(2026, 1, 1), date(2026, 4, 1)),
        (date(2027, 3, 31), date(2028, 3, 30)),
        (date(2026, 5, 1), date(2026, 6, 1)),
    ],
)
def test_sessions_in_one_school_cannot_overlap(starts_on: date, ends_on: date) -> None:
    existing = AcademicSessionFactory.create()

    with pytest.raises(ValidationError, match="overlaps"):
        create_academic_session(
            organisation=existing.organisation, starts_on=starts_on, ends_on=ends_on
        )


def test_sessions_of_different_schools_may_overlap() -> None:
    AcademicSessionFactory.create()

    create_academic_session(
        organisation=OrganisationFactory.create(), starts_on=APRIL, ends_on=MARCH
    )

    assert AcademicSession.unscoped.count() == 2


def test_database_rejects_overlaps_even_without_validation() -> None:
    existing = AcademicSessionFactory.create()

    with pytest.raises(IntegrityError), transaction.atomic():
        AcademicSession.unscoped.create(
            organisation=existing.organisation,
            name="overlap",
            starts_on=date(2026, 12, 1),
            ends_on=date(2027, 11, 30),
        )


def test_sessions_must_end_after_they_start() -> None:
    with pytest.raises(ValidationError, match="end after"):
        create_academic_session(
            organisation=OrganisationFactory.create(), starts_on=MARCH, ends_on=APRIL
        )


def test_sessions_cannot_run_longer_than_eighteen_months() -> None:
    with pytest.raises(ValidationError) as error:
        create_academic_session(
            organisation=OrganisationFactory.create(),
            starts_on=APRIL,
            ends_on=date(2028, 3, 31),
        )

    assert "ends_on" in error.value.message_dict


def test_session_names_are_unique_within_a_school() -> None:
    existing = AcademicSessionFactory.create(name="Current")

    with pytest.raises(ValidationError, match="already exists"):
        create_academic_session(
            organisation=existing.organisation,
            name="Current",
            starts_on=date(2028, 4, 1),
            ends_on=date(2029, 3, 31),
        )


def test_only_one_session_is_current() -> None:
    current = AcademicSessionFactory.create(is_current=True)

    with pytest.raises(IntegrityError), transaction.atomic():
        AcademicSessionFactory.create(
            organisation=current.organisation,
            name="next",
            starts_on=date(2027, 4, 1),
            ends_on=date(2028, 3, 31),
            is_current=True,
        )


def test_making_the_current_session_current_again_changes_nothing() -> None:
    session = AcademicSessionFactory.create(is_current=True)

    make_session_current(session=session)

    assert not AuditEvent.unscoped.exists()


def test_update_records_only_what_changed() -> None:
    session = AcademicSessionFactory.create()

    update_academic_session(session=session, starts_on=date(2026, 3, 15), ends_on=MARCH)

    session.refresh_from_db()
    assert session.starts_on == date(2026, 3, 15)
    assert AuditEvent.unscoped.get().changes == {"starts_on": ["2026-04-01", "2026-03-15"]}


def test_update_without_changes_records_nothing() -> None:
    session = AcademicSessionFactory.create()

    update_academic_session(session=session, starts_on=APRIL, ends_on=MARCH)

    assert not AuditEvent.unscoped.exists()


def test_sessions_are_isolated_by_row_level_security(as_application_role: SwitchRole) -> None:
    own = AcademicSessionFactory.create()
    other = AcademicSessionFactory.create()
    as_application_role()

    apply_database_scope(user_id=None, organisation_id=own.organisation_id)

    assert list(AcademicSession.unscoped.values_list("pk", flat=True)) == [own.pk]
    with pytest.raises(DatabaseError), transaction.atomic():
        AcademicSession.unscoped.create(
            organisation_id=other.organisation_id,
            name="intruder",
            starts_on=date(2030, 4, 1),
            ends_on=date(2031, 3, 31),
        )


def test_scoped_manager_lists_the_current_schools_sessions() -> None:
    own = AcademicSessionFactory.create(is_current=True)
    AcademicSessionFactory.create(is_current=True)

    with tenant_context(Tenant(organisation_id=own.organisation_id)):
        assert list(academic_sessions()) == [own]
        assert current_academic_session() == own
