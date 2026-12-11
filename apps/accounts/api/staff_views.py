from uuid import UUID

from django.contrib.auth import login
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.api.request import current_user
from apps.accounts.api.serializers import SessionUserSerializer
from apps.accounts.api.staff_serializers import (
    InvitationAcceptanceSerializer,
    InvitationPreviewSerializer,
    InvitationTokenSerializer,
    IssuedInviteSerializer,
    MemberRoleSerializer,
    StaffDirectorySerializer,
    StaffInviteInputSerializer,
    StaffMemberSerializer,
)
from apps.accounts.invites import invite_url
from apps.accounts.models import Membership, Role, StaffInvite
from apps.accounts.permissions import CanManageStaff
from apps.accounts.selectors import (
    active_memberships,
    invitation_preview,
    open_staff_invites,
    organisation_wide_roles,
    session_user,
    staff_members,
)
from apps.accounts.services import (
    IssuedInvite,
    accept_staff_invite,
    change_member_role,
    invite_staff,
    remove_staff_member,
    renew_staff_invite,
    revoke_staff_invite,
)
from apps.core.api.serializers import ErrorResponseSerializer
from apps.core.permissions import RequiresCsrfToken
from apps.tenancy.api.request import current_organisation
from apps.tenancy.api.schema import TENANT_PARAMETERS
from apps.tenancy.database import transaction_database_scope
from apps.tenancy.models import Campus
from apps.tenancy.permissions import require_tenant

TAGS = ["staff"]
ERRORS = {
    400: ErrorResponseSerializer,
    401: ErrorResponseSerializer,
    403: ErrorResponseSerializer,
}
NOT_FOUND = {404: ErrorResponseSerializer}
PUBLIC_ERRORS = {
    400: ErrorResponseSerializer,
    403: ErrorResponseSerializer,
    404: ErrorResponseSerializer,
    429: ErrorResponseSerializer,
}


def actor_roles(request: Request) -> frozenset[Role]:
    return organisation_wide_roles(
        user_id=current_user(request).pk, organisation_id=require_tenant(request).organisation_id
    )


def invite_campus(campus_id: UUID | None) -> Campus | None:
    if campus_id is None:
        return None
    campus = Campus.objects.filter(pk=campus_id, is_active=True).first()
    if campus is None:
        raise ValidationError({"campus_id": [_("Choose a campus of your school.")]})
    return campus


def issued_response(issued: IssuedInvite, status_code: int = status.HTTP_200_OK) -> Response:
    payload = {"invite": issued.invite, "invite_url": invite_url(issued.token)}
    return Response(IssuedInviteSerializer(payload).data, status=status_code)


def organisation_invite(invite_id: UUID) -> StaffInvite:
    return get_object_or_404(
        StaffInvite.objects.select_related("campus", "invited_by"), pk=invite_id
    )


def organisation_member(request: Request, membership_id: UUID) -> Membership:
    return get_object_or_404(
        active_memberships().select_related("user", "campus"),
        pk=membership_id,
        organisation_id=require_tenant(request).organisation_id,
    )


class StaffDirectoryView(APIView):
    permission_classes = (CanManageStaff,)

    @extend_schema(
        operation_id="staff_directory",
        parameters=TENANT_PARAMETERS,
        responses={200: StaffDirectorySerializer, **ERRORS},
        tags=TAGS,
    )
    def get(self, request: Request) -> Response:
        organisation_id = require_tenant(request).organisation_id
        directory: dict[str, object] = {
            "members": staff_members(organisation_id=organisation_id),
            "invites": open_staff_invites(organisation_id=organisation_id),
        }
        return Response(StaffDirectorySerializer(directory).data)


class StaffInviteListView(APIView):
    permission_classes = (CanManageStaff,)

    @extend_schema(
        operation_id="staff_invites_create",
        parameters=TENANT_PARAMETERS,
        request=StaffInviteInputSerializer,
        responses={201: IssuedInviteSerializer, **ERRORS},
        tags=TAGS,
    )
    def post(self, request: Request) -> Response:
        serializer = StaffInviteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        issued = invite_staff(
            organisation=current_organisation(request),
            phone=data["phone"],
            full_name=data["full_name"],
            role=Role(data["role"]),
            campus=invite_campus(data["campus_id"]),
            invited_by=current_user(request),
            actor_roles=actor_roles(request),
        )
        return issued_response(issued, status.HTTP_201_CREATED)


class StaffInviteDetailView(APIView):
    permission_classes = (CanManageStaff,)

    @extend_schema(
        operation_id="staff_invites_revoke",
        parameters=TENANT_PARAMETERS,
        responses={204: None, **ERRORS, **NOT_FOUND},
        tags=TAGS,
    )
    def delete(self, request: Request, invite_id: UUID) -> Response:
        revoke_staff_invite(
            invite=organisation_invite(invite_id),
            actor=current_user(request),
            actor_roles=actor_roles(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class StaffInviteLinkView(APIView):
    permission_classes = (CanManageStaff,)

    @extend_schema(
        operation_id="staff_invites_renew_link",
        parameters=TENANT_PARAMETERS,
        request=None,
        responses={200: IssuedInviteSerializer, **ERRORS, **NOT_FOUND},
        tags=TAGS,
    )
    def post(self, request: Request, invite_id: UUID) -> Response:
        issued = renew_staff_invite(
            invite=organisation_invite(invite_id),
            actor=current_user(request),
            actor_roles=actor_roles(request),
        )
        return issued_response(issued)


class StaffMemberDetailView(APIView):
    permission_classes = (CanManageStaff,)

    @extend_schema(
        operation_id="staff_members_change_role",
        parameters=TENANT_PARAMETERS,
        request=MemberRoleSerializer,
        responses={200: StaffMemberSerializer, **ERRORS, **NOT_FOUND},
        tags=TAGS,
    )
    def patch(self, request: Request, membership_id: UUID) -> Response:
        serializer = MemberRoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = change_member_role(
            membership=organisation_member(request, membership_id),
            role=Role(serializer.validated_data["role"]),
            actor=current_user(request),
            actor_roles=actor_roles(request),
        )
        return Response(StaffMemberSerializer(membership).data)

    @extend_schema(
        operation_id="staff_members_remove",
        parameters=TENANT_PARAMETERS,
        responses={204: None, **ERRORS, **NOT_FOUND},
        tags=TAGS,
    )
    def delete(self, request: Request, membership_id: UUID) -> Response:
        remove_staff_member(
            membership=organisation_member(request, membership_id),
            actor=current_user(request),
            actor_roles=actor_roles(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class InvitationView(APIView):
    permission_classes = (RequiresCsrfToken,)
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "invitation"


class InvitationPreviewView(InvitationView):
    @extend_schema(
        operation_id="invitations_preview",
        request=InvitationTokenSerializer,
        responses={200: InvitationPreviewSerializer, **PUBLIC_ERRORS},
        tags=["invitations"],
    )
    def post(self, request: Request) -> Response:
        serializer = InvitationTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preview = invitation_preview(token=serializer.validated_data["token"])
        if preview is None:
            raise NotFound(
                _("This invite link is not valid. Ask your school for a new one."),
                code="invite_invalid",
            )
        return Response(InvitationPreviewSerializer(preview).data)


class InvitationAcceptanceView(InvitationView):
    @extend_schema(
        operation_id="invitations_accept",
        request=InvitationAcceptanceSerializer,
        responses={200: SessionUserSerializer, **PUBLIC_ERRORS},
        tags=["invitations"],
    )
    def post(self, request: Request) -> Response:
        serializer = InvitationAcceptanceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = accept_staff_invite(
            token=serializer.validated_data["token"],
            password=serializer.validated_data["password"],
        )
        login(request._request, user)
        with transaction_database_scope(user_id=user.pk):
            payload = SessionUserSerializer(session_user(user_id=user.pk)).data
        return Response(payload)
