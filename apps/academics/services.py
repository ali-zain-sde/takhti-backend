from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from string import ascii_uppercase
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils.translation import gettext_lazy as _
from django_stubs_ext import StrOrPromise

from apps.academics.models import (
    AcademicSession,
    ClassSubject,
    SchoolClass,
    Section,
    Stage,
    Subject,
)
from apps.academics.presets import CLASS_PRESETS, SUBJECT_PRESETS, SubjectPreset
from apps.accounts.models import User
from apps.audit.services import changed_fields, record_event
from apps.tenancy.models import Campus, Organisation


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


POSITION_STEP = 10
MAXIMUM_PRESET_SECTIONS = 10


@dataclass(frozen=True, slots=True)
class PresetResult:
    classes: int
    sections: int
    subjects: int


@transaction.atomic
def create_class(
    *, campus: Campus, name: str, stage: Stage, actor: User | None = None
) -> SchoolClass:
    highest = SchoolClass.unscoped.filter(campus=campus).aggregate(highest=Max("position"))
    school_class = SchoolClass(
        organisation_id=campus.organisation_id,
        campus=campus,
        name=name.strip(),
        stage=stage,
        position=(highest["highest"] or 0) + POSITION_STEP,
    )
    school_class.full_clean()
    school_class.save()
    record_event(
        action="class.created",
        actor=actor,
        organisation_id=campus.organisation_id,
        target=school_class,
        changes={"name": [None, school_class.name], "stage": [None, stage]},
    )
    return school_class


@transaction.atomic
def rename_class(*, school_class: SchoolClass, name: str, actor: User | None = None) -> SchoolClass:
    changes = changed_fields({"name": school_class.name}, {"name": name.strip()})
    if not changes:
        return school_class
    school_class.name = name.strip()
    school_class.full_clean()
    school_class.save(update_fields=("name", "updated_at"))
    record_event(
        action="class.updated",
        actor=actor,
        organisation_id=school_class.organisation_id,
        target=school_class,
        changes=changes,
    )
    return school_class


@transaction.atomic
def delete_class(*, school_class: SchoolClass, actor: User | None = None) -> None:
    record_event(
        action="class.deleted",
        actor=actor,
        organisation_id=school_class.organisation_id,
        target=school_class,
        changes={
            "name": [school_class.name, None],
            "sections": [list(school_class.sections.values_list("name", flat=True)), None],
        },
    )
    school_class.delete()


@transaction.atomic
def add_section(*, school_class: SchoolClass, name: str = "", actor: User | None = None) -> Section:
    section = Section(
        organisation_id=school_class.organisation_id,
        school_class=school_class,
        name=name.strip() or next_section_name(school_class),
    )
    section.full_clean()
    section.save()
    record_event(
        action="section.created",
        actor=actor,
        organisation_id=school_class.organisation_id,
        target=section,
        changes={"class": [None, school_class.name], "name": [None, section.name]},
    )
    return section


@transaction.atomic
def update_section(
    *, section: Section, name: str, capacity: int | None, actor: User | None = None
) -> Section:
    changes = changed_fields(
        {"name": section.name, "capacity": section.capacity},
        {"name": name.strip(), "capacity": capacity},
    )
    if not changes:
        return section
    section.name = name.strip()
    section.capacity = capacity
    section.full_clean()
    section.save(update_fields=("name", "capacity", "updated_at"))
    record_event(
        action="section.updated",
        actor=actor,
        organisation_id=section.organisation_id,
        target=section,
        changes=changes,
    )
    return section


@transaction.atomic
def remove_section(*, section: Section, actor: User | None = None) -> None:
    record_event(
        action="section.deleted",
        actor=actor,
        organisation_id=section.organisation_id,
        target=section,
        changes={"class": [section.school_class.name, None], "name": [section.name, None]},
    )
    section.delete()


def next_section_name(school_class: SchoolClass) -> str:
    taken = set(Section.unscoped.filter(school_class=school_class).values_list("name", flat=True))
    for letter in ascii_uppercase:
        if letter not in taken:
            return letter
    raise ValidationError(
        {"name": _("Give the new section a name.")}, code="section_letters_exhausted"
    )


@transaction.atomic
def apply_class_presets(
    *,
    campus: Campus,
    stages: Collection[Stage],
    sections_per_class: int,
    include_subjects: bool,
    actor: User | None = None,
) -> PresetResult:
    _validate_preset_request(stages, sections_per_class)
    existing = set(SchoolClass.unscoped.filter(campus=campus).values_list("name", flat=True))
    classes = SchoolClass.unscoped.bulk_create(
        SchoolClass(
            organisation_id=campus.organisation_id,
            campus=campus,
            name=preset.name,
            stage=preset.stage,
            position=preset.position,
        )
        for preset in CLASS_PRESETS
        if preset.stage in stages and preset.name not in existing
    )
    sections = Section.unscoped.bulk_create(
        Section(organisation_id=campus.organisation_id, school_class=school_class, name=letter)
        for school_class in classes
        for letter in ascii_uppercase[:sections_per_class]
    )
    created_subjects = 0
    if include_subjects:
        subjects, created_subjects = _ensure_subjects(campus.organisation_id, stages)
        ClassSubject.unscoped.bulk_create(
            ClassSubject(
                organisation_id=campus.organisation_id,
                school_class=school_class,
                subject=subjects[preset.name],
            )
            for school_class in classes
            for preset in SUBJECT_PRESETS[Stage(school_class.stage)]
        )
    result = PresetResult(classes=len(classes), sections=len(sections), subjects=created_subjects)
    record_event(
        action="class_structure.preset_applied",
        actor=actor,
        organisation_id=campus.organisation_id,
        target=campus,
        changes={
            "stages": [None, sorted(stages)],
            "classes": [None, result.classes],
            "sections": [None, result.sections],
            "subjects": [None, result.subjects],
        },
    )
    return result


def _validate_preset_request(stages: Collection[Stage], sections_per_class: int) -> None:
    errors: dict[str, StrOrPromise] = {}
    if not stages:
        errors["stages"] = _("Choose at least one stage.")
    if not 1 <= sections_per_class <= MAXIMUM_PRESET_SECTIONS:
        errors["sections_per_class"] = _("Choose between 1 and 10 sections per class.")
    if errors:
        raise ValidationError(errors, code="invalid_preset")


def _ensure_subjects(
    organisation_id: UUID, stages: Collection[Stage]
) -> tuple[dict[str, Subject], int]:
    wanted: dict[str, SubjectPreset] = {
        preset.name: preset for stage in stages for preset in SUBJECT_PRESETS[stage]
    }
    existing = Subject.unscoped.filter(organisation_id=organisation_id)
    by_name = {subject.name: subject for subject in existing}
    codes = {subject.code for subject in by_name.values()}
    missing = []
    for name, preset in wanted.items():
        if name in by_name:
            continue
        code = _free_code(preset.code, codes)
        codes.add(code)
        missing.append(Subject(organisation_id=organisation_id, name=name, code=code))
    for subject in Subject.unscoped.bulk_create(missing):
        by_name[subject.name] = subject
    return by_name, len(missing)


def _free_code(code: str, taken: set[str]) -> str:
    if code not in taken:
        return code
    suffix = 2
    while f"{code}{suffix}" in taken:
        suffix += 1
    return f"{code}{suffix}"
