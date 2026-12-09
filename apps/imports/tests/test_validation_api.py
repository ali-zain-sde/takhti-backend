import csv
import io

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.academics.tests.factories import SchoolClassFactory, SectionFactory
from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import AuditEvent
from apps.imports.models import ImportBatch
from apps.imports.services import upload_student_import
from apps.imports.tests.helpers import workbook_bytes
from apps.tenancy.models import Campus
from apps.tenancy.tests.factories import CampusFactory

pytestmark = pytest.mark.django_db

ROWS: list[list[object]] = [
    ["Name", "Father", "Phone", "Class", "Section"],
    ["Ayesha Khan", "Imran Khan", "0300-1234567", "5", "A"],
    ["=HYPERLINK(1)", "Ahmed", "12345", "Class 12", ""],
    ["Bilal", "Raza", "03211234567", "Class 5", "a"],
]
MAPPING = {
    "student_name": 0,
    "father_name": 1,
    "father_phone": 2,
    "class_name": 3,
    "section_name": 4,
}


def uploaded(campus: Campus) -> ImportBatch:
    school_class = SchoolClassFactory.create(campus=campus, name="Class 5")
    SectionFactory.create(school_class=school_class, name="A")
    return upload_student_import(campus=campus, file_name="r.xlsx", data=workbook_bytes(ROWS))


def signed_in(campus: Campus, role: Role = Role.OWNER) -> APIClient:
    membership = MembershipFactory.create(organisation=campus.organisation, role=role)
    client = APIClient()
    client.force_login(membership.user)
    return client


def validation_url(batch: ImportBatch) -> str:
    return reverse("imports:validation", args=[batch.pk])


def test_validation_reports_good_and_bad_rows() -> None:
    campus = CampusFactory.create()
    batch = uploaded(campus)

    response = signed_in(campus).post(
        validation_url(batch), {"mapping": MAPPING | {"admission_number": None}}, format="json"
    )

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert (body["status"], body["valid_row_count"], body["invalid_row_count"]) == (
        "validated",
        2,
        1,
    )
    assert body["invalid_rows"] == [
        {
            "row_number": 3,
            "cells": ["=HYPERLINK(1)", "Ahmed", "12345", "Class 12", ""],
            "issues": {
                "father_phone": "Enter a valid Pakistani mobile number, for example 0300 1234567.",
                "class_name": "This class is not set up for the campus.",
            },
        }
    ]
    assert [column["field"] for column in body["columns"]] == list(MAPPING)
    assert AuditEvent.unscoped.filter(action="import.validated", target_id=batch.pk).exists()


@pytest.mark.parametrize(
    ("mapping", "message"),
    [
        ({"student_name": 0}, "Choose columns for: Father name, Father phone, Class."),
        (MAPPING | {"address": 0}, "Each column can only be used for one field."),
        (MAPPING | {"nickname": 1}, "Unknown fields: nickname."),
        (MAPPING | {"address": 40}, "A column does not exist in the file."),
    ],
)
def test_mapping_mistakes_are_explained(mapping: dict[str, int], message: str) -> None:
    campus = CampusFactory.create()
    batch = uploaded(campus)

    response = signed_in(campus).post(validation_url(batch), {"mapping": mapping}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["field_errors"] == {"mapping": [message]}


def test_error_report_lists_failing_rows_safely_for_excel() -> None:
    campus = CampusFactory.create()
    batch = uploaded(campus)
    client = signed_in(campus)
    client.post(validation_url(batch), {"mapping": MAPPING}, format="json")

    response = client.get(reverse("imports:errors", args=[batch.pk]))

    assert response.status_code == status.HTTP_200_OK
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    content = response.content.decode("utf-8")
    assert content.startswith("﻿")
    rows = list(csv.reader(io.StringIO(content.removeprefix("﻿"))))
    assert rows[0] == ["Name", "Father", "Phone", "Class", "Section", "Errors"]
    assert rows[1][0] == "'=HYPERLINK(1)"
    assert rows[1][5] == (
        "Father phone: Enter a valid Pakistani mobile number, for example 0300 1234567.; "
        "Class: This class is not set up for the campus."
    )
    assert len(rows) == 2


def test_only_school_managers_validate_or_download() -> None:
    campus = CampusFactory.create()
    batch = uploaded(campus)
    client = signed_in(campus, Role.TEACHER)

    responses = [
        client.post(validation_url(batch), {"mapping": MAPPING}, format="json"),
        client.get(reverse("imports:errors", args=[batch.pk])),
    ]

    assert {response.status_code for response in responses} == {status.HTTP_403_FORBIDDEN}
