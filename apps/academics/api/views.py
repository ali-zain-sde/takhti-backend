from uuid import UUID

from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.api.serializers import (
    AcademicSessionInputSerializer,
    AcademicSessionSerializer,
)
from apps.academics.models import AcademicSession
from apps.academics.selectors import academic_sessions
from apps.academics.services import create_academic_session, make_session_current
from apps.accounts.api.request import current_user
from apps.accounts.permissions import CanManageSchool, IsMember
from apps.core.api.pagination import StandardCursorPagination
from apps.core.api.serializers import ErrorResponseSerializer
from apps.tenancy.api.request import current_organisation
from apps.tenancy.api.schema import TENANT_PARAMETERS

ERRORS = {
    400: ErrorResponseSerializer,
    401: ErrorResponseSerializer,
    403: ErrorResponseSerializer,
}


class AcademicSessionPagination(StandardCursorPagination):
    ordering = "-starts_on"


@extend_schema_view(
    get=extend_schema(
        operation_id="academic_sessions_list",
        parameters=TENANT_PARAMETERS,
        responses={200: AcademicSessionSerializer(many=True), **ERRORS},
        tags=["academic sessions"],
    ),
    post=extend_schema(
        operation_id="academic_sessions_create",
        parameters=TENANT_PARAMETERS,
        request=AcademicSessionInputSerializer,
        responses={201: AcademicSessionSerializer, **ERRORS},
        tags=["academic sessions"],
    ),
)
class AcademicSessionListView(generics.ListCreateAPIView[AcademicSession]):
    serializer_class = AcademicSessionSerializer
    pagination_class = AcademicSessionPagination

    def get_permissions(self) -> list[BasePermission]:
        return [CanManageSchool()] if self.request.method == "POST" else [IsMember()]

    def get_queryset(self) -> QuerySet[AcademicSession]:
        return academic_sessions()

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        serializer = AcademicSessionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = create_academic_session(
            organisation=current_organisation(request),
            actor=current_user(request),
            **serializer.validated_data,
        )
        return Response(AcademicSessionSerializer(session).data, status=status.HTTP_201_CREATED)


class AcademicSessionActivateView(APIView):
    permission_classes = (CanManageSchool,)

    @extend_schema(
        operation_id="academic_sessions_activate",
        parameters=TENANT_PARAMETERS,
        request=None,
        responses={200: AcademicSessionSerializer, 404: ErrorResponseSerializer, **ERRORS},
        tags=["academic sessions"],
    )
    def post(self, request: Request, session_id: UUID) -> Response:
        session = make_session_current(
            session=get_object_or_404(academic_sessions(), pk=session_id),
            actor=current_user(request),
        )
        return Response(AcademicSessionSerializer(session).data)
