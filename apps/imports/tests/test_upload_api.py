import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, transaction
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import AuditEvent
from apps.conftest import SwitchRole
from apps.imports.api.serializers import MAXIMUM_UPLOAD_BYTES
from apps.imports.models import ImportBatch
from apps.imports.services import upload_student_import
from apps.imports.tests.helpers import REGISTER, workbook_bytes
from apps.tenancy.database import apply_database_scope
from apps.tenancy.models import Campus
from apps.tenancy.tests.factories import CampusFactory

pytestmark = pytest.mark.django_db

UPLOAD_URL = reverse("imports:student-upload")


def signed_in(campus: Campus, role: Role = Role.OWNER) -> APIClient:
    membership = MembershipFactory.create(organisation=campus.organisation, role=role)
    client = APIClient()
    client.force_login(membership.user)
    return client


def register_file(name: str = "register.xlsx", data: bytes | None = None) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, workbook_bytes(REGISTER) if data is None else data)


def test_uploading_a_register_suggests_a_mapping_and_previews_rows() -> None:
    campus = CampusFactory.create()

    response = signed_in(campus).post(UPLOAD_URL, {"file": register_file()}, format="multipart")

    assert response.status_code == status.HTTP_201_CREATED
    body = response.json()
    assert body["file_name"] == "register.xlsx"
    assert body["row_count"] == 2
    assert body["status"] == "uploaded"
    assert [(column["header"], column["field"]) for column in body["columns"]] == [
        ("Sr #", None),
        ("Name of Student", "student_name"),
        ("F/Name", "father_name"),
        ("Contact No.", "father_phone"),
        ("Class", "class_name"),
        ("Sec", "section_name"),
        ("DOB", "date_of_birth"),
    ]
    assert body["sample_rows"][0][1] == "Ayesha Khan"
    assert {"key": "student_name", "name": "Student name", "is_required": True} in body[
        "available_fields"
    ]
    batch = ImportBatch.unscoped.get(pk=body["id"])
    assert batch.campus == campus
    assert len(batch.rows) == 2
    assert AuditEvent.unscoped.filter(action="import.uploaded", target_id=batch.pk).exists()


def test_an_uploaded_batch_can_be_read_back() -> None:
    campus = CampusFactory.create()
    client = signed_in(campus)
    created = client.post(UPLOAD_URL, {"file": register_file()}, format="multipart").json()

    response = client.get(reverse("imports:batch", args=[created["id"]]))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["columns"] == created["columns"]


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("register.pdf", b"%PDF", "Upload an Excel (.xlsx) or CSV file."),
        ("register.csv", b"Name\n", "The file needs a header row and at least one student."),
        (
            "register.csv",
            b"x" * (MAXIMUM_UPLOAD_BYTES + 1),
            "Upload a file smaller than 5 MB.",
        ),
    ],
)
def test_unusable_files_are_explained(name: str, data: bytes, message: str) -> None:
    campus = CampusFactory.create()

    response = signed_in(campus).post(
        UPLOAD_URL, {"file": register_file(name, data)}, format="multipart"
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["field_errors"] == {"file": [message]}
    assert not ImportBatch.unscoped.exists()


def test_only_school_managers_upload() -> None:
    campus = CampusFactory.create()

    response = signed_in(campus, Role.TEACHER).post(
        UPLOAD_URL, {"file": register_file()}, format="multipart"
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_batches_of_other_schools_are_not_found() -> None:
    foreign = upload_student_import(
        campus=CampusFactory.create(), file_name="r.xlsx", data=workbook_bytes(REGISTER)
    )

    response = signed_in(CampusFactory.create()).get(reverse("imports:batch", args=[foreign.pk]))

    assert response.status_code == status.HTTP_404_NOT_FOUND


def test_batches_are_isolated_by_row_level_security(as_application_role: SwitchRole) -> None:
    own = upload_student_import(
        campus=CampusFactory.create(), file_name="own.xlsx", data=workbook_bytes(REGISTER)
    )
    other = CampusFactory.create()
    as_application_role()

    apply_database_scope(user_id=None, organisation_id=own.organisation_id)

    assert list(ImportBatch.unscoped.values_list("pk", flat=True)) == [own.pk]
    with pytest.raises(DatabaseError), transaction.atomic():
        ImportBatch.unscoped.create(
            organisation_id=other.organisation_id,
            campus=other,
            kind="students",
            status="uploaded",
            file_name="x.csv",
            row_count=0,
        )
