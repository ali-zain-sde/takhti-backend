from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.audit.services import changed_fields, record_event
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


@transaction.atomic
def rename_organisation(
    *, organisation: Organisation, name: str, actor: User | None = None
) -> Organisation:
    before = {"name": organisation.name}
    organisation.name = name.strip()
    changes = changed_fields(before, {"name": organisation.name})
    if not changes:
        return organisation
    organisation.full_clean()
    organisation.save(update_fields=("name", "updated_at"))
    record_event(
        action="organisation.updated",
        actor=actor,
        organisation_id=organisation.pk,
        target=organisation,
        changes=changes,
    )
    return organisation


@transaction.atomic
def update_campus(
    *,
    campus: Campus,
    name: str,
    province: Province,
    city: str,
    actor: User | None = None,
) -> Campus:
    before = _campus_snapshot(campus)
    campus.name = name.strip()
    campus.province = province
    campus.city = city.strip()
    changes = changed_fields(before, _campus_snapshot(campus))
    if not changes:
        return campus
    campus.full_clean()
    campus.save(update_fields=("name", "province", "city", "updated_at"))
    record_event(
        action="campus.updated",
        actor=actor,
        organisation_id=campus.organisation_id,
        target=campus,
        changes=changes,
    )
    return campus


def available_campus_slug(*, organisation: Organisation, name: str) -> str:
    base = slugify(name) or "main"
    taken = set(
        Campus.unscoped.filter(organisation=organisation, slug__startswith=base).values_list(
            "slug", flat=True
        )
    )
    if base not in taken:
        return base
    suffix = 2
    while f"{base}-{suffix}" in taken:
        suffix += 1
    return f"{base}-{suffix}"


def _campus_snapshot(campus: Campus) -> dict[str, object]:
    return {"name": campus.name, "province": campus.province, "city": campus.city}
