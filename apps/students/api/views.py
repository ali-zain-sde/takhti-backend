from uuid import UUID

from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.models import Section
from apps.academics.selectors import section_in_scope
from apps.accounts.api.request import current_user
from apps.accounts.permissions import CanManageSchool, IsMember
from apps.core.api.pagination import StandardCursorPagination
from apps.core.api.serializers import ErrorResponseSerializer
from apps.students.api.serializers import (
    AdmissionInputSerializer,
    AdmissionNumberInputSerializer,
    StudentFilterSerializer,
    StudentListItemSerializer,
    StudentProfileSerializer,
    WithdrawalInputSerializer,
)
from apps.students.models import Student
from apps.students.selectors import StudentFilters, student_directory, student_profiles
from apps.students.services import (
    AdmissionDetails,
    FamilyDetails,
    admit_student,
    change_admission_number,
    withdraw_student,
)
from apps.tenancy.api.request import current_organisation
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
    post=extend_schema(
        operation_id="students_admit",
        parameters=TENANT_PARAMETERS,
        request=AdmissionInputSerializer,
        responses={201: StudentProfileSerializer, 400: ErrorResponseSerializer, **ERRORS},
        tags=["students"],
    ),
)
class StudentListView(generics.ListCreateAPIView[Student]):
    serializer_class = StudentListItemSerializer
    pagination_class = StudentPagination

    def get_permissions(self) -> list[BasePermission]:
        return [CanManageSchool()] if self.request.method == "POST" else [IsMember()]

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        serializer = AdmissionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        student = admit_student(
            organisation=current_organisation(request),
            admission=AdmissionDetails(
                full_name=str(values["full_name"]),
                section=_section(request, values["section"]),
                gender=str(values.get("gender", "")),
                date_of_birth=values["date_of_birth"],
                admission_date=values["admission_date"],
                admission_number=str(values["admission_number"]),
                form_b_number=str(values["form_b_number"]),
                religion=str(values["religion"]),
                previous_school=str(values["previous_school"]),
            ),
            family=FamilyDetails(
                father_phone=str(values["father_phone"]),
                father_name=str(values["father_name"]),
                father_cnic=str(values["father_cnic"]),
                father_occupation=str(values["father_occupation"]),
                address=str(values["address"]),
            ),
            actor=current_user(request),
        )
        return Response(
            _profile(request, _student(request, student.pk)), status=status.HTTP_201_CREATED
        )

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
                status=values["status"],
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


class StudentWithdrawalView(APIView):
    permission_classes = (CanManageSchool,)

    @extend_schema(
        operation_id="students_withdraw",
        parameters=TENANT_PARAMETERS,
        request=WithdrawalInputSerializer,
        responses={200: StudentProfileSerializer, 400: ErrorResponseSerializer, **ERRORS},
        tags=["students"],
    )
    def post(self, request: Request, student_id: UUID) -> Response:
        serializer = WithdrawalInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student = withdraw_student(
            student=_student(request, student_id),
            withdrawn_on=serializer.validated_data["withdrawn_on"],
            reason=str(serializer.validated_data["reason"]),
            actor=current_user(request),
        )
        return Response(_profile(request, _student(request, student.pk)))


def _section(request: Request, section_id: UUID) -> Section:
    section = section_in_scope(section_id=section_id, campus_id=require_tenant(request).campus_id)
    if section is None:
        raise ValidationError(
            {"section": _("Choose a class and section on this campus.")}, code="invalid_section"
        )
    return section


def _student(request: Request, student_id: UUID) -> Student:
    campus_id = require_tenant(request).campus_id
    return get_object_or_404(student_profiles(campus_id=campus_id), pk=student_id)


def _profile(request: Request, student: Student) -> dict[str, object]:
    reveal_identity = bool(require_tenant(request).roles & CanManageSchool.allowed_roles)
    return dict(
        StudentProfileSerializer(student, context={"reveal_identity": reveal_identity}).data
    )
