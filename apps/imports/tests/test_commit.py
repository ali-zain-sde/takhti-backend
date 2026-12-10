from collections.abc import Callable
from contextlib import AbstractContextManager

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.tests.factories import SchoolClassFactory, SectionFactory
from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import AuditEvent
from apps.imports.committing import run_student_import
from apps.imports.models import ImportBatch, ImportStatus
from apps.imports.services import upload_student_import, validate_student_import
from apps.imports.tests.helpers import workbook_bytes
from apps.students.models import Family, Student
from apps.students.tests.factories import StudentFactory
from apps.tenancy.context import Tenant, tenant_context
from apps.tenancy.models import Campus
from apps.tenancy.tests.factories import CampusFactory

pytestmark = pytest.mark.django_db

CaptureCallbacks = Callable[..., AbstractContextManager[list[Callable[[], None]]]]

ROWS: list[list[object]] = [
    ["Name", "Father", "Phone", "Class", "Adm No"],
    ["Ayesha Khan", "Imran Khan", "0300-1234567", "5", "A-1"],
    ["Bilal Khan", "Imran Khan", "03001234567", "Class 5", "A-2"],
    ["Sara Ali", "Ali Raza", "0321 7654321", "5th", "A-3"],
    ["Broken", "Nobody", "123", "Class 12", "A-4"],
]
MAPPING = {
    "student_name": 0,
    "father_name": 1,
    "father_phone": 2,
    "class_name": 3,
    "admission_number": 4,
}


def validated(campus: Campus, rows: list[list[object]] | None = None) -> ImportBatch:
    school_class = SchoolClassFactory.create(campus=campus, name="Class 5")
    SectionFactory.create(school_class=school_class, name="A")
    batch = upload_student_import(
        campus=campus, file_name="r.xlsx", data=workbook_bytes(rows or ROWS)
    )
    return validate_student_import(batch=batch, mapping=MAPPING)


def run(batch: ImportBatch) -> ImportBatch:
    with tenant_context(Tenant(organisation_id=batch.organisation_id)):
        return run_student_import(batch_id=batch.pk)


def signed_in(campus: Campus, role: Role = Role.OWNER) -> APIClient:
    membership = MembershipFactory.create(organisation=campus.organisation, role=role)
    client = APIClient()
    client.force_login(membership.user)
    return client


def test_valid_rows_become_students_and_siblings_share_a_family() -> None:
    campus = CampusFactory.create()
    batch = run(validated(campus))

    assert batch.status == ImportStatus.COMPLETED
    assert (batch.processed_rows, batch.created_students, batch.skipped_rows) == (4, 3, 1)
    students = Student.unscoped.filter(campus=campus).order_by("admission_number")
    assert [student.full_name for student in students] == ["Ayesha Khan", "Bilal Khan", "Sara Ali"]
    assert students[0].family_id == students[1].family_id
    assert Family.unscoped.filter(organisation=campus.organisation).count() == 2
    assert students[0].section.name == "A"
    assert "5" in batch.row_errors
    assert AuditEvent.unscoped.filter(action="import.completed", target_id=batch.pk).exists()


def test_existing_families_and_admission_numbers_are_respected() -> None:
    campus = CampusFactory.create()
    batch = validated(campus)
    existing = StudentFactory.create(
        organisation=campus.organisation,
        campus=campus,
        admission_number="A-3",
        family__father_phone="+923001234567",
    )

    batch = run(batch)

    assert batch.created_students == 2
    assert batch.row_errors["4"] == {"admission_number": "This admission number is already in use."}
    assert Student.unscoped.get(admission_number="A-1").family_id == existing.family_id


def test_a_restarted_import_resumes_without_duplicates() -> None:
    campus = CampusFactory.create()
    batch = validated(campus)
    run(batch)
    batch.refresh_from_db()
    batch.status = ImportStatus.COMMITTING
    batch.save()

    batch = run(batch)

    assert Student.unscoped.filter(campus=campus).count() == 3
    assert batch.processed_rows == 4


def test_a_completed_import_is_not_run_again() -> None:
    campus = CampusFactory.create()
    batch = run(validated(campus))

    run(batch)

    assert Student.unscoped.filter(campus=campus).count() == 3


def test_committing_through_the_api_runs_in_the_background(
    django_capture_on_commit_callbacks: CaptureCallbacks,
) -> None:
    campus = CampusFactory.create()
    batch = validated(campus)
    client = signed_in(campus)

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(reverse("imports:commit", args=[batch.pk]))
    progress = client.get(reverse("imports:progress", args=[batch.pk]))

    assert response.status_code == status.HTTP_202_ACCEPTED
    assert progress.json() | {"id": None} == {
        "id": None,
        "status": "completed",
        "row_count": 4,
        "valid_row_count": 3,
        "processed_rows": 4,
        "created_students": 3,
        "skipped_rows": 1,
        "failure_reason": "",
    }


def test_imports_must_be_checked_before_committing() -> None:
    campus = CampusFactory.create()
    batch = upload_student_import(campus=campus, file_name="r.xlsx", data=workbook_bytes(ROWS))

    response = signed_in(campus).post(reverse("imports:commit", args=[batch.pk]))

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["field_errors"] == {
        "non_field_errors": ["Check the rows before importing."]
    }


def test_only_school_managers_commit() -> None:
    campus = CampusFactory.create()
    batch = validated(campus)

    response = signed_in(campus, Role.TEACHER).post(reverse("imports:commit", args=[batch.pk]))

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert not Student.unscoped.exists()
