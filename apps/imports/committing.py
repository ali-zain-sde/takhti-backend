from collections.abc import Sequence
from uuid import UUID

from django.db import transaction
from django.utils.translation import gettext_lazy as _

from apps.academics.models import Section
from apps.audit.services import record_event
from apps.imports.models import ImportBatch, ImportStatus
from apps.imports.structure import class_options, field_columns
from apps.imports.validation import RowResult, validate_rows
from apps.students.models import Family, Student

CHUNK_SIZE = 200
FAILURE_REASON = _("The import stopped unexpectedly. Try again.")

SectionKey = tuple[str, str]


def run_student_import(*, batch_id: UUID) -> ImportBatch:
    batch = ImportBatch.objects.get(pk=batch_id)
    if batch.status == ImportStatus.COMPLETED:
        return batch
    batch.status = ImportStatus.COMMITTING
    batch.save(update_fields=("status", "updated_at"))
    try:
        _commit_rows(batch)
    except Exception:
        batch.status = ImportStatus.FAILED
        batch.failure_reason = str(FAILURE_REASON)
        batch.save(update_fields=("status", "failure_reason", "updated_at"))
        raise
    batch.status = ImportStatus.COMPLETED
    batch.save(update_fields=("status", "updated_at"))
    record_event(
        action="import.completed",
        organisation_id=batch.organisation_id,
        target=batch,
        changes={
            "created_students": [None, batch.created_students],
            "skipped_rows": [None, batch.skipped_rows],
        },
    )
    return batch


def _commit_rows(batch: ImportBatch) -> None:
    results = validate_rows(batch.rows, field_columns(batch), class_options(batch))
    sections = {
        (section.school_class.name, section.name): section
        for section in Section.unscoped.filter(school_class__campus=batch.campus).select_related(
            "school_class"
        )
    }
    for start in range(batch.processed_rows, len(results), CHUNK_SIZE):
        chunk = results[start : start + CHUNK_SIZE]
        with transaction.atomic():
            created = _commit_chunk(batch, chunk, sections)
            batch.processed_rows = start + len(chunk)
            batch.created_students += created
            batch.skipped_rows += len(chunk) - created
            batch.save(
                update_fields=(
                    "processed_rows",
                    "created_students",
                    "skipped_rows",
                    "row_errors",
                    "updated_at",
                )
            )


def _commit_chunk(
    batch: ImportBatch, chunk: Sequence[RowResult], sections: dict[SectionKey, Section]
) -> int:
    taken = _taken_admission_numbers(batch.organisation_id, chunk)
    ready = []
    for result in chunk:
        number = result.values.get("admission_number", "")
        if result.is_valid and number and number.casefold() in taken:
            result.errors["admission_number"] = _("This admission number is already in use.")
        if result.is_valid:
            ready.append(result)
        else:
            batch.row_errors[str(result.row_number)] = {
                key: str(message) for key, message in result.errors.items()
            }
    families = _families_for(batch.organisation_id, ready)
    Student.unscoped.bulk_create(
        Student(
            organisation_id=batch.organisation_id,
            campus_id=batch.campus_id,
            family=families[result.values["father_phone"]],
            section=sections[(result.values["class_name"], result.values["section_name"])],
            full_name=result.values["student_name"],
            admission_number=result.values.get("admission_number", ""),
            date_of_birth=result.values.get("date_of_birth") or None,
            admission_date=result.values.get("admission_date") or None,
            gender=result.values.get("gender", ""),
            form_b_number=result.values.get("form_b_number", ""),
        )
        for result in ready
    )
    return len(ready)


def _taken_admission_numbers(organisation_id: UUID, chunk: Sequence[RowResult]) -> set[str]:
    numbers = [
        result.values["admission_number"] for result in chunk if "admission_number" in result.values
    ]
    if not numbers:
        return set()
    existing = Student.unscoped.filter(
        organisation_id=organisation_id, admission_number__in=numbers
    ).values_list("admission_number", flat=True)
    return {number.casefold() for number in existing}


def _families_for(organisation_id: UUID, ready: Sequence[RowResult]) -> dict[str, Family]:
    phones = {result.values["father_phone"] for result in ready}
    families = {
        family.father_phone: family
        for family in Family.unscoped.filter(
            organisation_id=organisation_id, father_phone__in=phones
        )
    }
    new_families: dict[str, Family] = {}
    for result in ready:
        phone = result.values["father_phone"]
        if phone in families or phone in new_families:
            continue
        new_families[phone] = Family(
            organisation_id=organisation_id,
            father_phone=phone,
            father_name=result.values["father_name"],
            father_cnic=result.values.get("father_cnic", ""),
            address=result.values.get("address", ""),
        )
    Family.unscoped.bulk_create(new_families.values())
    return families | new_families
