from drf_spectacular.utils import extend_schema
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.request import current_user
from apps.accounts.permissions import CanManageSchool, IsMember
from apps.core.api.serializers import ErrorResponseSerializer
from apps.onboarding.api.serializers import SchoolProfileInputSerializer, SchoolProfileSerializer
from apps.onboarding.selectors import school_profile
from apps.onboarding.services import save_school_profile
from apps.tenancy.api.request import current_organisation
from apps.tenancy.api.schema import TENANT_PARAMETERS

ERRORS = {
    400: ErrorResponseSerializer,
    401: ErrorResponseSerializer,
    403: ErrorResponseSerializer,
}


class SchoolProfileView(APIView):
    def get_permissions(self) -> list[BasePermission]:
        return [CanManageSchool()] if self.request.method == "PUT" else [IsMember()]

    @extend_schema(
        operation_id="school_profile_retrieve",
        parameters=TENANT_PARAMETERS,
        responses={200: SchoolProfileSerializer, **ERRORS},
        tags=["onboarding"],
    )
    def get(self, request: Request) -> Response:
        profile = school_profile(organisation=current_organisation(request))
        return Response(SchoolProfileSerializer(profile).data)

    @extend_schema(
        operation_id="school_profile_update",
        parameters=TENANT_PARAMETERS,
        request=SchoolProfileInputSerializer,
        responses={200: SchoolProfileSerializer, **ERRORS},
        tags=["onboarding"],
    )
    def put(self, request: Request) -> Response:
        serializer = SchoolProfileInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = save_school_profile(
            organisation=current_organisation(request),
            actor=current_user(request),
            **serializer.validated_data,
        )
        return Response(SchoolProfileSerializer(profile).data)
