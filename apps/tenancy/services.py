from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.audit.services import record_event
from apps.tenancy.models import Campus, Organisation, Province


@transaction.atomic
def create_organisation(*, name: str, slug: str, actor: User | None = None) -> Organisation:
    organisation = Organisation(name=name.strip(), slug=slug)
    organisation.full_clean()
    organisation.save()
    record_event(
        action="organisation.created",
        actor=actor,
        organisation_id=organisation.pk,
        target=organisation,
        changes={"name": [None, organisation.name], "slug": [None, organisation.slug]},
    )
    return organisation


@transaction.atomic
def create_campus(
    *,
    organisation: Organisation,
    name: str,
    slug: str,
    province: Province,
    city: str,
    actor: User | None = None,
) -> Campus:
    if not organisation.is_active:
        raise ValidationError(
            _("Campuses cannot be added to an inactive organisation."),
            code="organisation_inactive",
        )
    campus = Campus(
        organisation=organisation,
        name=name.strip(),
        slug=slug,
        province=province,
        city=city.strip(),
    )
    campus.full_clean()
    campus.save()
    record_event(
        action="campus.created",
        actor=actor,
        organisation_id=organisation.pk,
        target=campus,
        changes={
            "name": [None, campus.name],
            "slug": [None, campus.slug],
            "province": [None, campus.province],
            "city": [None, campus.city],
        },
    )
    return campus
