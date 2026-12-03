from datetime import date

from django.db import transaction

from apps.academics.models import AcademicSession
from apps.accounts.models import User
from apps.audit.services import changed_fields, record_event
from apps.tenancy.models import Organisation


def session_name(starts_on: date, ends_on: date) -> str:
    if starts_on.year == ends_on.year:
        return str(starts_on.year)
    return f"{starts_on.year}-{ends_on.year % 100:02d}"


@transaction.atomic
def create_academic_session(
    *,
    organisation: Organisation,
    starts_on: date,
    ends_on: date,
    name: str = "",
    make_current: bool = False,
    actor: User | None = None,
) -> AcademicSession:
    session = AcademicSession(
        organisation=organisation,
        name=name.strip() or session_name(starts_on, ends_on),
        starts_on=starts_on,
        ends_on=ends_on,
    )
    session.full_clean()
    session.save()
    record_event(
        action="academic_session.created",
        actor=actor,
        organisation_id=organisation.pk,
        target=session,
        changes=changed_fields({}, _snapshot(session)),
    )
    if make_current:
        make_session_current(session=session, actor=actor)
    return session


@transaction.atomic
def update_academic_session(
    *,
    session: AcademicSession,
    starts_on: date,
    ends_on: date,
    name: str = "",
    actor: User | None = None,
) -> AcademicSession:
    before = _snapshot(session)
    session.starts_on = starts_on
    session.ends_on = ends_on
    session.name = name.strip() or session_name(starts_on, ends_on)
    changes = changed_fields(before, _snapshot(session))
    if not changes:
        return session
    session.full_clean()
    session.save()
    record_event(
        action="academic_session.updated",
        actor=actor,
        organisation_id=session.organisation_id,
        target=session,
        changes=changes,
    )
    return session


@transaction.atomic
def make_session_current(*, session: AcademicSession, actor: User | None = None) -> AcademicSession:
    if session.is_current:
        return session
    (
        AcademicSession.unscoped.select_for_update()
        .filter(organisation_id=session.organisation_id, is_current=True)
        .update(is_current=False)
    )
    session.is_current = True
    session.save(update_fields=("is_current", "updated_at"))
    record_event(
        action="academic_session.activated",
        actor=actor,
        organisation_id=session.organisation_id,
        target=session,
        changes={"is_current": [False, True]},
    )
    return session


def _snapshot(session: AcademicSession) -> dict[str, object]:
    return {
        "name": session.name,
        "starts_on": session.starts_on.isoformat(),
        "ends_on": session.ends_on.isoformat(),
    }
