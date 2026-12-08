from dataclasses import asdict

from django.db import transaction

from apps.accounts.models import User
from apps.audit.services import record_event
from apps.imports.fields import STUDENT_FIELDS
from apps.imports.matching import suggest_mapping
from apps.imports.models import ImportBatch, ImportKind, ImportStatus
from apps.imports.parsing import parse_table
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
