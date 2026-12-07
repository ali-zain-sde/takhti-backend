from uuid import UUID

from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.api.serializers import (
    ClassInputSerializer,
    ClassPresetInputSerializer,
    ClassRenameSerializer,
    ClassStructureSerializer,
    SchoolClassSerializer,
    SectionInputSerializer,
    SectionSerializer,
    SectionUpdateSerializer,
)
from apps.academics.models import SchoolClass, Section
from apps.academics.selectors import class_structure
from apps.academics.services import (
    add_section,
    apply_class_presets,
    create_class,
    delete_class,
    remove_section,
    rename_class,
    update_section,
)
from apps.accounts.api.request import current_user
from apps.accounts.permissions import CanManageSchool, IsMember
from apps.core.api.serializers import ErrorResponseSerializer
from apps.tenancy.api.request import current_campus
from apps.tenancy.api.schema import TENANT_PARAMETERS
from apps.tenancy.models import Campus

TAGS = ["classes"]
ERRORS = {
    400: ErrorResponseSerializer,
    401: ErrorResponseSerializer,
    403: ErrorResponseSerializer,
}
NOT_FOUND = {404: ErrorResponseSerializer}


def structure_response(campus: Campus) -> Response:
    return Response(
        ClassStructureSerializer({"campus": campus, "classes": class_structure(campus=campus)}).data
    )


def campus_classes(request: Request) -> QuerySet[SchoolClass]:
    return SchoolClass.objects.filter(campus=current_campus(request))


def campus_sections(request: Request) -> QuerySet[Section]:
    return Section.objects.select_related("school_class").filter(
        school_class__campus=current_campus(request)
    )


class ManagedView(APIView):
    def get_permissions(self) -> list[BasePermission]:
        return [IsMember()] if self.request.method == "GET" else [CanManageSchool()]


class ClassStructureView(ManagedView):
    @extend_schema(
        operation_id="class_structure_retrieve",
        parameters=TENANT_PARAMETERS,
        responses={200: ClassStructureSerializer, **ERRORS},
        tags=TAGS,
    )
    def get(self, request: Request) -> Response:
        return structure_response(current_campus(request))


class ClassPresetView(ManagedView):
    @extend_schema(
        operation_id="class_structure_apply_presets",
        parameters=TENANT_PARAMETERS,
        request=ClassPresetInputSerializer,
        responses={200: ClassStructureSerializer, **ERRORS},
        tags=TAGS,
    )
    def post(self, request: Request) -> Response:
        serializer = ClassPresetInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        campus = current_campus(request)
        apply_class_presets(campus=campus, actor=current_user(request), **serializer.validated_data)
        return structure_response(campus)


class ClassListView(ManagedView):
    @extend_schema(
        operation_id="classes_create",
        parameters=TENANT_PARAMETERS,
        request=ClassInputSerializer,
        responses={201: SchoolClassSerializer, **ERRORS},
        tags=TAGS,
    )
    def post(self, request: Request) -> Response:
        serializer = ClassInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        school_class = create_class(
            campus=current_campus(request), actor=current_user(request), **serializer.validated_data
        )
        return Response(SchoolClassSerializer(school_class).data, status=status.HTTP_201_CREATED)


class ClassDetailView(ManagedView):
    @extend_schema(
        operation_id="classes_rename",
        parameters=TENANT_PARAMETERS,
        request=ClassRenameSerializer,
        responses={200: SchoolClassSerializer, **ERRORS, **NOT_FOUND},
        tags=TAGS,
    )
    def patch(self, request: Request, class_id: UUID) -> Response:
        serializer = ClassRenameSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        school_class = rename_class(
            school_class=get_object_or_404(campus_classes(request), pk=class_id),
            actor=current_user(request),
            **serializer.validated_data,
        )
        return Response(SchoolClassSerializer(school_class).data)

    @extend_schema(
        operation_id="classes_delete",
        parameters=TENANT_PARAMETERS,
        responses={204: None, **ERRORS, **NOT_FOUND},
        tags=TAGS,
    )
    def delete(self, request: Request, class_id: UUID) -> Response:
        delete_class(
            school_class=get_object_or_404(campus_classes(request), pk=class_id),
            actor=current_user(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ClassSectionListView(ManagedView):
    @extend_schema(
        operation_id="sections_create",
        parameters=TENANT_PARAMETERS,
        request=SectionInputSerializer,
        responses={201: SectionSerializer, **ERRORS, **NOT_FOUND},
        tags=TAGS,
    )
    def post(self, request: Request, class_id: UUID) -> Response:
        serializer = SectionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        section = add_section(
            school_class=get_object_or_404(campus_classes(request), pk=class_id),
            actor=current_user(request),
            **serializer.validated_data,
        )
        return Response(SectionSerializer(section).data, status=status.HTTP_201_CREATED)


class SectionDetailView(ManagedView):
    @extend_schema(
        operation_id="sections_update",
        parameters=TENANT_PARAMETERS,
        request=SectionUpdateSerializer,
        responses={200: SectionSerializer, **ERRORS, **NOT_FOUND},
        tags=TAGS,
    )
    def patch(self, request: Request, section_id: UUID) -> Response:
        serializer = SectionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        section = update_section(
            section=get_object_or_404(campus_sections(request), pk=section_id),
            actor=current_user(request),
            **serializer.validated_data,
        )
        return Response(SectionSerializer(section).data)

    @extend_schema(
        operation_id="sections_delete",
        parameters=TENANT_PARAMETERS,
        responses={204: None, **ERRORS, **NOT_FOUND},
        tags=TAGS,
    )
    def delete(self, request: Request, section_id: UUID) -> Response:
        remove_section(
            section=get_object_or_404(campus_sections(request), pk=section_id),
            actor=current_user(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
