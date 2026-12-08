from uuid import UUID

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.request import current_user
from apps.accounts.permissions import CanManageSchool
from apps.core.api.serializers import ErrorResponseSerializer
from apps.imports.api.serializers import ImportBatchSerializer, ImportUploadSerializer
from apps.imports.models import ImportBatch
from apps.imports.services import upload_student_import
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
