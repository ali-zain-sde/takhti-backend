from uuid import UUID

from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.request import current_user
from apps.accounts.permissions import CanManageSchool, IsMember
from apps.core.api.pagination import StandardCursorPagination
from apps.core.api.serializers import ErrorResponseSerializer
from apps.students.api.serializers import (
    AdmissionNumberInputSerializer,
    StudentFilterSerializer,
    StudentListItemSerializer,
    StudentProfileSerializer,
)
from apps.students.models import Student
from apps.students.selectors import StudentFilters, student_directory, student_profiles
from apps.students.services import change_admission_number
from apps.tenancy.api.schema import TENANT_PARAMETERS
from apps.tenancy.permissions import require_tenant

ERRORS = {
    401: ErrorResponseSerializer,
    403: ErrorResponseSerializer,
    404: ErrorResponseSerializer,
}


class StudentPagination(StandardCursorPagination):
    ordering = ("full_name", "id")


@extend_schema_view(
    get=extend_schema(
        operation_id="students_list",
        parameters=[*TENANT_PARAMETERS, StudentFilterSerializer],
        responses={
            200: StudentListItemSerializer(many=True),
            400: ErrorResponseSerializer,
            401: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
        },
        tags=["students"],
    ),
)
class StudentListView(generics.ListAPIView[Student]):
    permission_classes = (IsMember,)
    serializer_class = StudentListItemSerializer
    pagination_class = StudentPagination

    def get_queryset(self) -> QuerySet[Student]:
        filters = StudentFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        values = filters.validated_data
        return student_directory(
            filters=StudentFilters(
                campus_id=require_tenant(self.request).campus_id,
                school_class_id=values.get("school_class"),
                section_id=values.get("section"),
                gender=values.get("gender", ""),
                search=values.get("search", ""),
            )
        )


class StudentDetailView(APIView):
    permission_classes = (IsMember,)

    @extend_schema(
        operation_id="students_retrieve",
        parameters=TENANT_PARAMETERS,
        responses={200: StudentProfileSerializer, **ERRORS},
        tags=["students"],
    )
    def get(self, request: Request, student_id: UUID) -> Response:
        return Response(_profile(request, _student(request, student_id)))


class StudentAdmissionNumberView(APIView):
    permission_classes = (CanManageSchool,)

    @extend_schema(
        operation_id="students_admission_number_update",
        parameters=TENANT_PARAMETERS,
        request=AdmissionNumberInputSerializer,
        responses={200: StudentProfileSerializer, 400: ErrorResponseSerializer, **ERRORS},
        tags=["students"],
    )
    def put(self, request: Request, student_id: UUID) -> Response:
        serializer = AdmissionNumberInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student = change_admission_number(
            student=_student(request, student_id),
            actor=current_user(request),
            **serializer.validated_data,
        )
        return Response(_profile(request, _student(request, student.pk)))


def _student(request: Request, student_id: UUID) -> Student:
    campus_id = require_tenant(request).campus_id
    return get_object_or_404(student_profiles(campus_id=campus_id), pk=student_id)


def _profile(request: Request, student: Student) -> dict[str, object]:
    reveal_identity = bool(require_tenant(request).roles & CanManageSchool.allowed_roles)
    return dict(
        StudentProfileSerializer(student, context={"reveal_identity": reveal_identity}).data
    )
