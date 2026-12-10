import csv
import io
from collections.abc import Mapping
from dataclasses import asdict

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.audit.services import record_event
from apps.imports.fields import STUDENT_FIELDS
from apps.imports.matching import suggest_mapping
from apps.imports.models import ImportBatch, ImportKind, ImportStatus
from apps.imports.parsing import parse_table
from apps.imports.structure import class_options
from apps.imports.tasks import commit_student_import
from apps.imports.validation import validate_rows
from apps.tenancy.models import Campus


@transaction.atomic
def upload_student_import(
    *, campus: Campus, file_name: str, data: bytes, actor: User | None = None
) -> ImportBatch:
    table = parse_table(file_name=file_name, data=data)
    batch = ImportBatch.unscoped.create(
        organisation_id=campus.organisation_id,
        campus=campus,
        created_by=actor,
        kind=ImportKind.STUDENTS,
        status=ImportStatus.UPLOADED,
        file_name=file_name[:255],
        headers=table.headers,
        rows=table.rows,
        column_mapping=[asdict(match) for match in suggest_mapping(table.headers, STUDENT_FIELDS)],
        row_count=len(table.rows),
    )
    record_event(
        action="import.uploaded",
        actor=actor,
        organisation_id=campus.organisation_id,
        target=batch,
        changes={"file_name": [None, batch.file_name], "row_count": [None, batch.row_count]},
    )
    return batch


_FIELD_NAMES = {field.key: field for field in STUDENT_FIELDS}
_FORMULA_PREFIXES = ("=", "+", "-", "@")


@transaction.atomic
def validate_student_import(
    *, batch: ImportBatch, mapping: Mapping[str, int | None], actor: User | None = None
) -> ImportBatch:
    columns = {key: column for key, column in mapping.items() if column is not None}
    _check_mapping(batch, columns)
    results = validate_rows(batch.rows, columns, class_options(batch))
    suggested = {entry["column"]: entry for entry in batch.column_mapping}
    chosen = {column: key for key, column in columns.items()}
    batch.column_mapping = [
        {
            "column": column,
            "header": header,
            "field": chosen.get(column),
            "confidence": _confidence(suggested.get(column, {}), chosen.get(column)),
        }
        for column, header in enumerate(batch.headers)
    ]
    batch.row_errors = {
        str(result.row_number): {key: str(message) for key, message in result.errors.items()}
        for result in results
        if not result.is_valid
    }
    batch.valid_row_count = sum(result.is_valid for result in results)
    batch.status = ImportStatus.VALIDATED
    batch.save(
        update_fields=("column_mapping", "row_errors", "valid_row_count", "status", "updated_at")
    )
    record_event(
        action="import.validated",
        actor=actor,
        organisation_id=batch.organisation_id,
        target=batch,
        changes={
            "valid_rows": [None, batch.valid_row_count],
            "invalid_rows": [None, len(batch.row_errors)],
        },
    )
    return batch


def error_report_csv(batch: ImportBatch) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([*batch.headers, str(_("Errors"))])
    for row_number, errors in sorted(batch.row_errors.items(), key=lambda item: int(item[0])):
        cells = batch.rows[int(row_number) - 2]
        summary = "; ".join(
            f"{field.label}: {errors[field.key]}" for field in STUDENT_FIELDS if field.key in errors
        )
        writer.writerow([_safe_cell(cell) for cell in [*cells, summary]])
    return "\ufeff" + buffer.getvalue()


def _check_mapping(batch: ImportBatch, columns: Mapping[str, int]) -> None:
    unknown = sorted(set(columns) - set(_FIELD_NAMES))
    if unknown:
        raise ValidationError(
            {"mapping": _("Unknown fields: %(fields)s.") % {"fields": ", ".join(unknown)}},
            code="unknown_field",
        )
    if any(column < 0 or column >= len(batch.headers) for column in columns.values()):
        raise ValidationError({"mapping": _("A column does not exist in the file.")})
    if len(set(columns.values())) != len(columns):
        raise ValidationError({"mapping": _("Each column can only be used for one field.")})
    missing = [
        str(field.label) for field in STUDENT_FIELDS if field.required and field.key not in columns
    ]
    if missing:
        raise ValidationError(
            {"mapping": _("Choose columns for: %(fields)s.") % {"fields": ", ".join(missing)}},
            code="mapping_incomplete",
        )


def _confidence(suggestion: Mapping[str, object], field: str | None) -> float:
    if field is None:
        return 0.0
    if suggestion.get("field") == field:
        value = suggestion.get("confidence", 1.0)
        return float(value) if isinstance(value, int | float) else 1.0
    return 1.0


def _safe_cell(value: str) -> str:
    return f"'{value}" if value.startswith(_FORMULA_PREFIXES) else value


@transaction.atomic
def queue_student_import(*, batch: ImportBatch, actor: User | None = None) -> ImportBatch:
    if batch.status not in (ImportStatus.VALIDATED, ImportStatus.FAILED):
        raise ValidationError(_("Check the rows before importing."), code="not_validated")
    if batch.valid_row_count == 0:
        raise ValidationError(_("There are no rows ready to import."), code="nothing_to_import")
    batch.status = ImportStatus.QUEUED
    batch.failure_reason = ""
    batch.save(update_fields=("status", "failure_reason", "updated_at"))
    record_event(
        action="import.queued",
        actor=actor,
        organisation_id=batch.organisation_id,
        target=batch,
        changes={"valid_rows": [None, batch.valid_row_count]},
    )
    transaction.on_commit(
        lambda: commit_student_import.delay(
            str(batch.pk), organisation_id=str(batch.organisation_id)
        )
    )
    return batch
