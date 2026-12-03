from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.academics.services import create_academic_session, update_academic_session
from apps.accounts.models import User
from apps.onboarding.selectors import SchoolProfile, school_profile
from apps.tenancy.models import Organisation, Province
from apps.tenancy.services import (
    available_campus_slug,
    create_campus,
    rename_organisation,
    update_campus,
)


@transaction.atomic
def save_school_profile(
    *,
    organisation: Organisation,
    school_name: str,
    campus_name: str,
    province: Province,
    city: str,
    session_starts_on: date,
    session_ends_on: date,
    actor: User | None = None,
) -> SchoolProfile:
    current = school_profile(organisation=organisation)
    with _fields_renamed({"name": "school_name"}):
        rename_organisation(organisation=organisation, name=school_name, actor=actor)
    with _fields_renamed({"name": "campus_name"}):
        if current.campus is None:
            create_campus(
                organisation=organisation,
                name=campus_name,
                slug=available_campus_slug(organisation=organisation, name=campus_name),
                province=province,
                city=city,
                actor=actor,
            )
        else:
            update_campus(
                campus=current.campus, name=campus_name, province=province, city=city, actor=actor
            )
    with _fields_renamed({"starts_on": "session_starts_on", "ends_on": "session_ends_on"}):
        if current.session is None:
            create_academic_session(
                organisation=organisation,
                starts_on=session_starts_on,
                ends_on=session_ends_on,
                make_current=True,
                actor=actor,
            )
        else:
            update_academic_session(
                session=current.session,
                starts_on=session_starts_on,
                ends_on=session_ends_on,
                actor=actor,
            )
    return school_profile(organisation=organisation)


@contextmanager
def _fields_renamed(names: Mapping[str, str]) -> Iterator[None]:
    try:
        yield
    except ValidationError as error:
        if not hasattr(error, "error_dict"):
            raise
        raise ValidationError(
            {names.get(field, field): messages for field, messages in error.error_dict.items()}
        ) from error
