from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.db.models import Prefetch, Q, QuerySet
from django.utils import timezone

from apps.accounts.invites import (
    InviteStatus,
    hash_invite_token,
    invite_organisation_id,
    invite_status,
)
from apps.accounts.models import Membership, Role, StaffInvite, User
from apps.tenancy.database import transaction_database_scope


@dataclass(frozen=True, slots=True)
class InvitationPreview:
    organisation: str
    campus: str | None
    full_name: str
    phone: str
    role: Role
    status: InviteStatus
    has_account: bool
    expires_at: datetime


def active_memberships() -> QuerySet[Membership]:
    return Membership.unscoped.filter(is_active=True, organisation__is_active=True).filter(
        Q(campus__isnull=True) | Q(campus__is_active=True)
    )


def session_user(*, user_id: UUID) -> User:
    memberships = (
        active_memberships()
        .select_related("organisation", "campus")
        .order_by("organisation__name", "campus__name")
    )
    return User.objects.prefetch_related(
        Prefetch("memberships", queryset=memberships, to_attr="active_memberships")
    ).get(pk=user_id)


def staff_members(*, organisation_id: UUID) -> QuerySet[Membership]:
    return (
        active_memberships()
        .filter(organisation_id=organisation_id)
        .select_related("user", "campus")
        .order_by("user__full_name", "campus__name")
    )


def open_staff_invites(*, organisation_id: UUID) -> QuerySet[StaffInvite]:
    return (
        StaffInvite.unscoped.filter(
            organisation_id=organisation_id, accepted_at__isnull=True, revoked_at__isnull=True
        )
        .select_related("campus", "invited_by")
        .order_by("-created_at")
    )


def organisation_wide_roles(*, user_id: UUID, organisation_id: UUID) -> frozenset[Role]:
    roles = (
        active_memberships()
        .filter(user_id=user_id, organisation_id=organisation_id, campus__isnull=True)
        .values_list("role", flat=True)
    )
    return frozenset(Role(role) for role in roles)


def invitation_preview(*, token: str) -> InvitationPreview | None:
    organisation_id = invite_organisation_id(token)
    if organisation_id is None:
        return None
    with transaction_database_scope(user_id=None, organisation_id=organisation_id):
        invite = StaffInvite.unscoped.select_related("organisation", "campus").get(
            token_hash=hash_invite_token(token)
        )
        return InvitationPreview(
            organisation=invite.organisation.name,
            campus=invite.campus.name if invite.campus else None,
            full_name=invite.full_name,
            phone=invite.phone,
            role=Role(invite.role),
            status=invite_status(invite, now=timezone.now()),
            has_account=User.objects.filter(phone=invite.phone, is_active=True).exists(),
            expires_at=invite.expires_at,
        )
