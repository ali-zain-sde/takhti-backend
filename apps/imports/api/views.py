from uuid import UUID

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.request import current_user
from apps.accounts.permissions import CanManageSchool
from apps.core.api.serializers import ErrorResponseSerializer
from apps.imports.api.serializers import (
    ImportBatchSerializer,
    ImportProgressSerializer,
    ImportUploadSerializer,
    ImportValidationInputSerializer,
    ImportValidationSerializer,
)
from apps.imports.models import ImportBatch
from apps.imports.services import (
    error_report_csv,
    queue_student_import,
    upload_student_import,
    validate_student_import,
)
from apps.tenancy.api.request import current_campus
from apps.tenancy.api.schema import TENANT_PARAMETERS

ERRORS = {
    400: ErrorResponseSerializer,
    401: ErrorResponseSerializer,
    403: ErrorResponseSerializer,
}


class StudentImportUploadView(APIView):
    permission_classes = (CanManageSchool,)
    parser_classes = (MultiPartParser,)

    @extend_schema(
        operation_id="student_imports_upload",
        parameters=TENANT_PARAMETERS,
        request={"multipart/form-data": ImportUploadSerializer},
        responses={201: ImportBatchSerializer, **ERRORS},
        tags=["imports"],
    )
    def post(self, request: Request) -> Response:
        serializer = ImportUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        upload = serializer.validated_data["file"]
        batch = upload_student_import(
            campus=current_campus(request),
            file_name=upload.name,
            data=upload.read(),
            actor=current_user(request),
        )
        return Response(ImportBatchSerializer(batch).data, status=status.HTTP_201_CREATED)


class ImportBatchView(APIView):
    permission_classes = (CanManageSchool,)

    @extend_schema(
        operation_id="imports_retrieve",
        parameters=TENANT_PARAMETERS,
        responses={200: ImportBatchSerializer, 404: ErrorResponseSerializer, **ERRORS},
        tags=["imports"],
    )
    def get(self, request: Request, batch_id: UUID) -> Response:
        batch = get_object_or_404(ImportBatch.objects.all(), pk=batch_id)
        return Response(ImportBatchSerializer(batch).data)


class ImportValidationView(APIView):
    permission_classes = (CanManageSchool,)

    @extend_schema(
        operation_id="imports_validate",
        parameters=TENANT_PARAMETERS,
        request=ImportValidationInputSerializer,
        responses={200: ImportValidationSerializer, 404: ErrorResponseSerializer, **ERRORS},
        tags=["imports"],
    )
    def post(self, request: Request, batch_id: UUID) -> Response:
        serializer = ImportValidationInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        batch = validate_student_import(
            batch=get_object_or_404(ImportBatch.objects.all(), pk=batch_id),
            mapping=serializer.validated_data["mapping"],
            actor=current_user(request),
        )
        return Response(ImportValidationSerializer(batch).data)


class ImportErrorReportView(APIView):
    permission_classes = (CanManageSchool,)

    @extend_schema(
        operation_id="imports_error_report",
        parameters=TENANT_PARAMETERS,
        responses={
            (200, "text/csv"): OpenApiResponse(response=OpenApiTypes.STR),
            404: ErrorResponseSerializer,
            **ERRORS,
        },
        tags=["imports"],
    )
    def get(self, request: Request, batch_id: UUID) -> HttpResponse:
        batch = get_object_or_404(ImportBatch.objects.all(), pk=batch_id)
        response = HttpResponse(error_report_csv(batch), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="import-errors.csv"'
        return response


class ImportCommitView(APIView):
    permission_classes = (CanManageSchool,)

    @extend_schema(
        operation_id="imports_commit",
        parameters=TENANT_PARAMETERS,
        request=None,
        responses={202: ImportProgressSerializer, 404: ErrorResponseSerializer, **ERRORS},
        tags=["imports"],
    )
    def post(self, request: Request, batch_id: UUID) -> Response:
        batch = queue_student_import(
            batch=get_object_or_404(ImportBatch.objects.all(), pk=batch_id),
            actor=current_user(request),
        )
        batch.refresh_from_db()
        return Response(ImportProgressSerializer(batch).data, status=status.HTTP_202_ACCEPTED)


class ImportProgressView(APIView):
    permission_classes = (CanManageSchool,)

    @extend_schema(
        operation_id="imports_progress",
        parameters=TENANT_PARAMETERS,
        responses={200: ImportProgressSerializer, 404: ErrorResponseSerializer, **ERRORS},
        tags=["imports"],
    )
    def get(self, request: Request, batch_id: UUID) -> Response:
        batch = get_object_or_404(ImportBatch.objects.all(), pk=batch_id)
        return Response(ImportProgressSerializer(batch).data)
