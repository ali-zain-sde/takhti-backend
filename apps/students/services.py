from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.audit.services import changed_fields, record_event
from apps.core.identity import mask_identity_number
from apps.students.models import (
    AdmissionNumberChange,
    Family,
    Guardian,
    GuardianRelation,
    Student,
)
from apps.tenancy.models import Organisation

_IDENTITY_FIELDS = frozenset({"father_cnic", "cnic"})


@transaction.atomic
def create_family(
    *,
    organisation: Organisation,
    father_phone: str,
    father_name: str,
    father_cnic: str = "",
    address: str = "",
    actor: User | None = None,
) -> Family:
    family = Family(
        organisation=organisation,
        father_phone=father_phone,
        father_name=father_name.strip(),
        father_cnic=father_cnic,
        address=address.strip(),
    )
    family.full_clean()
    family.save()
    record_event(
        action="family.created",
        actor=actor,
        organisation_id=organisation.pk,
        target=family,
        changes=_redacted(changed_fields({}, _family_snapshot(family))),
    )
    return family


@transaction.atomic
def update_family(
    *,
    family: Family,
    father_phone: str,
    father_name: str,
    father_cnic: str = "",
    address: str = "",
    actor: User | None = None,
) -> Family:
    before = _family_snapshot(family)
    family.father_phone = father_phone
    family.father_name = father_name.strip()
    family.father_cnic = father_cnic
    family.address = address.strip()
    family.full_clean()
    changes = changed_fields(before, _family_snapshot(family))
    if not changes:
        return family
    _ensure_father_phone_is_not_a_guardian(family=family)
    family.save()
    record_event(
        action="family.updated",
        actor=actor,
        organisation_id=family.organisation_id,
        target=family,
        changes=_redacted(changes),
    )
    return family


@transaction.atomic
def add_guardian(
    *,
    family: Family,
    relation: GuardianRelation,
    full_name: str,
    phone: str,
    cnic: str = "",
    receives_messages: bool = True,
    actor: User | None = None,
) -> Guardian:
    guardian = Guardian(
        organisation_id=family.organisation_id,
        family=family,
        relation=relation,
        full_name=full_name.strip(),
        phone=phone,
        cnic=cnic,
        receives_messages=receives_messages,
    )
    guardian.full_clean()
    _ensure_not_the_father(guardian=guardian)
    guardian.save()
    record_event(
        action="guardian.added",
        actor=actor,
        organisation_id=family.organisation_id,
        target=guardian,
        changes=_redacted(changed_fields({}, _guardian_snapshot(guardian))),
    )
    return guardian


@transaction.atomic
def update_guardian(
    *,
    guardian: Guardian,
    relation: GuardianRelation,
    full_name: str,
    phone: str,
    cnic: str = "",
    receives_messages: bool = True,
    actor: User | None = None,
) -> Guardian:
    before = _guardian_snapshot(guardian)
    guardian.relation = relation
    guardian.full_name = full_name.strip()
    guardian.phone = phone
    guardian.cnic = cnic
    guardian.receives_messages = receives_messages
    guardian.full_clean()
    changes = changed_fields(before, _guardian_snapshot(guardian))
    if not changes:
        return guardian
    _ensure_not_the_father(guardian=guardian)
    guardian.save()
    record_event(
        action="guardian.updated",
        actor=actor,
        organisation_id=guardian.organisation_id,
        target=guardian,
        changes=_redacted(changes),
    )
    return guardian


@transaction.atomic
def remove_guardian(*, guardian: Guardian, actor: User | None = None) -> None:
    record_event(
        action="guardian.removed",
        actor=actor,
        organisation_id=guardian.organisation_id,
        target=guardian,
        changes=_redacted(
            {field: [value, None] for field, value in _guardian_snapshot(guardian).items()}
        ),
    )
    guardian.delete()


@transaction.atomic
def change_admission_number(
    *,
    student: Student,
    admission_number: str,
    reason: str = "",
    actor: User | None = None,
) -> Student:
    locked = Student.unscoped.select_for_update().get(pk=student.pk)
    previous_number = locked.admission_number
    new_number = admission_number.strip()
    if new_number == previous_number:
        return locked
    if not new_number:
        raise ValidationError(
            {"admission_number": _("Enter an admission number.")}, code="required"
        )
    _ensure_admission_number_is_free(student=locked, number=new_number)
    locked.admission_number = new_number
    locked.full_clean()
    change = AdmissionNumberChange(
        organisation_id=locked.organisation_id,
        student=locked,
        previous_number=previous_number,
        new_number=new_number,
        reason=reason.strip(),
        changed_by=actor,
    )
    change.full_clean()
    locked.save(update_fields=["admission_number", "updated_at"])
    change.save()
    record_event(
        action="student.admission_number_changed",
        actor=actor,
        organisation_id=locked.organisation_id,
        target=locked,
        changes={"admission_number": [previous_number, new_number]},
    )
    return locked


def _ensure_admission_number_is_free(*, student: Student, number: str) -> None:
    taken = (
        Student.unscoped.filter(
            organisation_id=student.organisation_id, admission_number__iexact=number
        )
        .exclude(pk=student.pk)
        .exists()
    )
    if taken:
        raise ValidationError(
            {"admission_number": _("This admission number is already in use.")},
            code="admission_number_taken",
        )


def _ensure_not_the_father(*, guardian: Guardian) -> None:
    if guardian.phone == guardian.family.father_phone:
        raise ValidationError(
            {"phone": _("This is the father's number. Add a different contact.")},
            code="father_phone",
        )


def _ensure_father_phone_is_not_a_guardian(*, family: Family) -> None:
    if family.guardians.filter(phone=family.father_phone).exists():
        raise ValidationError(
            {"father_phone": _("Another contact in this family already uses this number.")},
            code="guardian_phone",
        )


def _redacted(changes: dict[str, list[object]]) -> dict[str, list[object]]:
    return {
        field: [_masked(value) for value in values] if field in _IDENTITY_FIELDS else values
        for field, values in changes.items()
    }


def _masked(value: object) -> object:
    return mask_identity_number(value) if isinstance(value, str) else value


def _family_snapshot(family: Family) -> dict[str, object]:
    return {
        "father_phone": family.father_phone,
        "father_name": family.father_name,
        "father_cnic": family.father_cnic,
        "address": family.address,
    }


def _guardian_snapshot(guardian: Guardian) -> dict[str, object]:
    return {
        "relation": guardian.relation,
        "full_name": guardian.full_name,
        "phone": guardian.phone,
        "cnic": guardian.cnic,
        "receives_messages": guardian.receives_messages,
    }
