from dataclasses import dataclass
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.academics.models import Section
from apps.accounts.models import User
from apps.audit.services import changed_fields, record_event
from apps.core.identity import mask_identity_number
from apps.core.phone import normalize_pakistani_mobile
from apps.students.models import (
    AdmissionNumberChange,
    Family,
    Guardian,
    GuardianRelation,
    Student,
    StudentStatus,
)
from apps.tenancy.models import Organisation

_IDENTITY_FIELDS = frozenset({"father_cnic", "cnic", "form_b_number"})


@dataclass(frozen=True, slots=True)
class FamilyDetails:
    father_phone: str
    father_name: str
    father_cnic: str = ""
    father_occupation: str = ""
    address: str = ""


@dataclass(frozen=True, slots=True)
class AdmissionDetails:
    full_name: str
    section: Section
    gender: str = ""
    date_of_birth: date | None = None
    admission_date: date | None = None
    admission_number: str = ""
    form_b_number: str = ""
    religion: str = ""
    previous_school: str = ""


@transaction.atomic
def admit_student(
    *,
    organisation: Organisation,
    admission: AdmissionDetails,
    family: FamilyDetails,
    actor: User | None = None,
) -> Student:
    household = _family_for_admission(organisation=organisation, details=family, actor=actor)
    student = Student(
        organisation=organisation,
        campus_id=admission.section.school_class.campus_id,
        family=household,
        section=admission.section,
        full_name=admission.full_name.strip(),
        admission_number=admission.admission_number.strip(),
        gender=admission.gender,
        date_of_birth=admission.date_of_birth,
        admission_date=admission.admission_date or timezone.localdate(),
        form_b_number=admission.form_b_number,
        religion=admission.religion.strip(),
        previous_school=admission.previous_school.strip(),
    )
    if student.admission_number:
        _ensure_admission_number_is_free(student=student, number=student.admission_number)
    student.full_clean()
    student.save()
    record_event(
        action="student.admitted",
        actor=actor,
        organisation_id=organisation.pk,
        target=student,
        changes=_redacted(changed_fields({}, _student_snapshot(student))),
    )
    return student


@transaction.atomic
def withdraw_student(
    *,
    student: Student,
    withdrawn_on: date,
    reason: str = "",
    actor: User | None = None,
) -> Student:
    locked = Student.unscoped.select_for_update(of=("self",)).get(pk=student.pk)
    if locked.status == StudentStatus.WITHDRAWN:
        raise ValidationError(
            _("This student has already been withdrawn."), code="already_withdrawn"
        )
    if locked.admission_date is not None and withdrawn_on < locked.admission_date:
        raise ValidationError(
            {"withdrawn_on": _("The withdrawal date is before the admission date.")},
            code="withdrawn_before_admission",
        )
    locked.status = StudentStatus.WITHDRAWN
    locked.withdrawn_on = withdrawn_on
    locked.withdrawal_reason = reason.strip()
    locked.full_clean()
    locked.save(update_fields=["status", "withdrawn_on", "withdrawal_reason", "updated_at"])
    record_event(
        action="student.withdrawn",
        actor=actor,
        organisation_id=locked.organisation_id,
        target=locked,
        changes={
            "status": [StudentStatus.ENROLLED.value, StudentStatus.WITHDRAWN.value],
            "withdrawn_on": [None, withdrawn_on.isoformat()],
            "withdrawal_reason": [None, locked.withdrawal_reason],
        },
    )
    return locked


@transaction.atomic
def create_family(
    *,
    organisation: Organisation,
    father_phone: str,
    father_name: str,
    father_cnic: str = "",
    father_occupation: str = "",
    address: str = "",
    actor: User | None = None,
) -> Family:
    family = Family(
        organisation=organisation,
        father_phone=father_phone,
        father_name=father_name.strip(),
        father_cnic=father_cnic,
        father_occupation=father_occupation.strip(),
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
    father_occupation: str = "",
    address: str = "",
    actor: User | None = None,
) -> Family:
    before = _family_snapshot(family)
    family.father_phone = father_phone
    family.father_name = father_name.strip()
    family.father_cnic = father_cnic
    family.father_occupation = father_occupation.strip()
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


def _family_for_admission(
    *, organisation: Organisation, details: FamilyDetails, actor: User | None
) -> Family:
    phone = _father_phone(details.father_phone)
    existing = (
        Family.unscoped.select_for_update()
        .filter(organisation=organisation, father_phone=phone)
        .first()
    )
    if existing is None:
        return create_family(
            organisation=organisation,
            father_phone=phone,
            father_name=details.father_name,
            father_cnic=details.father_cnic,
            father_occupation=details.father_occupation,
            address=details.address,
            actor=actor,
        )
    return update_family(
        family=existing,
        father_phone=existing.father_phone,
        father_name=existing.father_name,
        father_cnic=existing.father_cnic or details.father_cnic,
        father_occupation=existing.father_occupation or details.father_occupation,
        address=existing.address or details.address,
        actor=actor,
    )


def _father_phone(value: str) -> str:
    try:
        return normalize_pakistani_mobile(value)
    except ValidationError as error:
        raise ValidationError({"father_phone": error.messages}, code="invalid_phone") from error


def _student_snapshot(student: Student) -> dict[str, object]:
    return {
        "full_name": student.full_name,
        "admission_number": student.admission_number,
        "section": str(student.section_id),
        "gender": student.gender,
        "date_of_birth": _iso(student.date_of_birth),
        "admission_date": _iso(student.admission_date),
        "form_b_number": student.form_b_number,
        "religion": student.religion,
        "previous_school": student.previous_school,
    }


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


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
        "father_occupation": family.father_occupation,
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
