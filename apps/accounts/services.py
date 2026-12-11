from collections.abc import Set
from dataclasses import dataclass
from datetime import datetime

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.accounts.invites import (
    INVITE_LIFETIME,
    InviteStatus,
    hash_invite_token,
    invite_organisation_id,
    invite_status,
    new_invite_token,
)
from apps.accounts.models import ASSIGNABLE_ROLES, Membership, Role, StaffInvite, User
from apps.accounts.selectors import active_memberships
from apps.audit.services import record_event
from apps.tenancy.database import transaction_database_scope
from apps.tenancy.models import Campus, Organisation


@dataclass(frozen=True, slots=True)
class IssuedInvite:
    invite: StaffInvite
    token: str


@transaction.atomic
def grant_membership(
    *,
    user: User,
    organisation: Organisation,
    role: Role,
    campus: Campus | None = None,
    actor: User | None = None,
) -> Membership:
    _ensure_scope_is_active(organisation=organisation, campus=campus)
    existing = (
        Membership.unscoped.select_for_update()
        .filter(user=user, organisation=organisation, campus=campus)
        .first()
    )
    if existing is not None and existing.is_active:
        raise ValidationError(
            _("This person already has access to this organisation or campus."),
            code="membership_exists",
        )
    membership = existing or Membership(user=user, organisation=organisation, campus=campus)
    previous_role = existing.role if existing else None
    membership.role = role
    membership.is_active = True
    membership.full_clean()
    membership.save()
    record_event(
        action="membership.granted",
        actor=actor,
        organisation_id=organisation.pk,
        target=membership,
        changes={
            "user": [None, str(user.pk)],
            "campus": [None, str(campus.pk) if campus else None],
            "role": [previous_role, role],
            "is_active": [False if existing else None, True],
        },
    )
    return membership


@transaction.atomic
def revoke_membership(*, membership: Membership, actor: User | None = None) -> Membership:
    membership.is_active = False
    membership.save(update_fields=("is_active", "updated_at"))
    record_event(
        action="membership.revoked",
        actor=actor,
        organisation_id=membership.organisation_id,
        target=membership,
        changes={"is_active": [True, False]},
    )
    return membership


def _ensure_scope_is_active(*, organisation: Organisation, campus: Campus | None) -> None:
    if not organisation.is_active:
        raise ValidationError(
            _("Access cannot be granted to an inactive organisation."),
            code="organisation_inactive",
        )
    if campus is not None and not campus.is_active:
        raise ValidationError(
            _("Access cannot be granted to an inactive campus."),
            code="campus_inactive",
        )


@transaction.atomic
def invite_staff(
    *,
    organisation: Organisation,
    phone: str,
    full_name: str,
    role: Role,
    campus: Campus | None,
    invited_by: User,
    actor_roles: Set[Role],
) -> IssuedInvite:
    _ensure_can_assign(role=role, actor_roles=actor_roles)
    _ensure_scope_is_active(organisation=organisation, campus=campus)
    if active_memberships().filter(organisation=organisation, user__phone=phone).exists():
        raise ValidationError(
            {"phone": _("This person already has access to your school.")},
            code="already_member",
        )
    now = timezone.now()
    for superseded in _open_invites(organisation=organisation, phone=phone):
        _close_invite(superseded, actor=invited_by, now=now)
    token = new_invite_token()
    invite = StaffInvite(
        organisation=organisation,
        campus=campus,
        phone=phone,
        full_name=full_name,
        role=role,
        token_hash=hash_invite_token(token),
        expires_at=now + INVITE_LIFETIME,
        invited_by=invited_by,
    )
    invite.full_clean()
    invite.save()
    record_event(
        action="staff_invite.created",
        actor=invited_by,
        organisation_id=organisation.pk,
        target=invite,
        changes={
            "phone": [None, phone],
            "full_name": [None, full_name],
            "role": [None, role],
            "campus": [None, str(campus.pk) if campus else None],
        },
    )
    return IssuedInvite(invite=invite, token=token)


@transaction.atomic
def renew_staff_invite(*, invite: StaffInvite, actor: User, actor_roles: Set[Role]) -> IssuedInvite:
    _ensure_can_assign(role=Role(invite.role), actor_roles=actor_roles)
    _ensure_invite_is_open(invite)
    token = new_invite_token()
    previous_expiry = invite.expires_at
    invite.token_hash = hash_invite_token(token)
    invite.expires_at = timezone.now() + INVITE_LIFETIME
    invite.save(update_fields=("token_hash", "expires_at", "updated_at"))
    record_event(
        action="staff_invite.renewed",
        actor=actor,
        organisation_id=invite.organisation_id,
        target=invite,
        changes={"expires_at": [previous_expiry.isoformat(), invite.expires_at.isoformat()]},
    )
    return IssuedInvite(invite=invite, token=token)


@transaction.atomic
def revoke_staff_invite(*, invite: StaffInvite, actor: User, actor_roles: Set[Role]) -> None:
    _ensure_can_assign(role=Role(invite.role), actor_roles=actor_roles)
    _ensure_invite_is_open(invite)
    _close_invite(invite, actor=actor, now=timezone.now())


def accept_staff_invite(*, token: str, password: str) -> User:
    organisation_id = invite_organisation_id(token)
    if organisation_id is None:
        raise _invalid_invitation()
    with transaction_database_scope(user_id=None, organisation_id=organisation_id):
        invite = (
            StaffInvite.unscoped.select_for_update(of=("self",))
            .select_related("organisation", "campus")
            .get(token_hash=hash_invite_token(token))
        )
        status = invite_status(invite, now=timezone.now())
        if status is not InviteStatus.PENDING:
            raise _closed_invitation(status)
        user = _invitee_account(invite=invite, password=password)
        membership = grant_membership(
            user=user,
            organisation=invite.organisation,
            role=Role(invite.role),
            campus=invite.campus,
            actor=user,
        )
        invite.accepted_at = timezone.now()
        invite.accepted_by = user
        invite.save(update_fields=("accepted_at", "accepted_by", "updated_at"))
        record_event(
            action="staff_invite.accepted",
            actor=user,
            organisation_id=invite.organisation_id,
            target=invite,
            changes={"membership": [None, str(membership.pk)]},
        )
    return user


@transaction.atomic
def change_member_role(
    *, membership: Membership, role: Role, actor: User, actor_roles: Set[Role]
) -> Membership:
    _ensure_can_manage(membership=membership, actor=actor, actor_roles=actor_roles)
    _ensure_can_assign(role=role, actor_roles=actor_roles)
    if membership.role == role:
        return membership
    previous_role = membership.role
    membership.role = role
    membership.save(update_fields=("role", "updated_at"))
    record_event(
        action="membership.role_changed",
        actor=actor,
        organisation_id=membership.organisation_id,
        target=membership,
        changes={"role": [previous_role, role]},
    )
    return membership


def remove_staff_member(
    *, membership: Membership, actor: User, actor_roles: Set[Role]
) -> Membership:
    _ensure_can_manage(membership=membership, actor=actor, actor_roles=actor_roles)
    return revoke_membership(membership=membership, actor=actor)


def _ensure_can_assign(*, role: Role, actor_roles: Set[Role]) -> None:
    if role not in ASSIGNABLE_ROLES:
        raise ValidationError(
            {"role": _("Ownership cannot be given through staff access.")},
            code="role_not_assignable",
        )
    if role == Role.ADMIN and Role.OWNER not in actor_roles:
        raise PermissionDenied(_("Only an owner can manage admins."))


def _ensure_can_manage(*, membership: Membership, actor: User, actor_roles: Set[Role]) -> None:
    if membership.user_id == actor.pk:
        raise PermissionDenied(_("You cannot change your own access."))
    if membership.role == Role.OWNER:
        raise PermissionDenied(_("An owner's access cannot be changed here."))
    if membership.role == Role.ADMIN and Role.OWNER not in actor_roles:
        raise PermissionDenied(_("Only an owner can manage admins."))


def _ensure_invite_is_open(invite: StaffInvite) -> None:
    if invite.accepted_at is not None or invite.revoked_at is not None:
        raise ValidationError(
            _("This invite has already been used or cancelled."), code="invite_closed"
        )


def _open_invites(*, organisation: Organisation, phone: str) -> list[StaffInvite]:
    return list(
        StaffInvite.unscoped.select_for_update().filter(
            organisation=organisation,
            phone=phone,
            accepted_at__isnull=True,
            revoked_at__isnull=True,
        )
    )


def _close_invite(invite: StaffInvite, *, actor: User, now: datetime) -> None:
    invite.revoked_at = now
    invite.save(update_fields=("revoked_at", "updated_at"))
    record_event(
        action="staff_invite.revoked",
        actor=actor,
        organisation_id=invite.organisation_id,
        target=invite,
        changes={"revoked_at": [None, now.isoformat()]},
    )


def _invitee_account(*, invite: StaffInvite, password: str) -> User:
    user = User.objects.filter(phone=invite.phone).first()
    if user is None:
        return _register_invitee(invite=invite, password=password)
    if not user.is_active or not user.check_password(password):
        raise ValidationError(
            {"password": _("This is not the password for your existing account.")},
            code="invalid_credentials",
        )
    return user


def _register_invitee(*, invite: StaffInvite, password: str) -> User:
    user = User(phone=invite.phone, full_name=invite.full_name)
    try:
        validate_password(password, user)
    except ValidationError as error:
        raise ValidationError({"password": error.messages}, code="weak_password") from error
    user.set_password(password)
    user.full_clean()
    user.save()
    record_event(
        action="user.registered",
        actor=user,
        organisation_id=invite.organisation_id,
        target=user,
        changes={"phone": [None, user.phone], "full_name": [None, user.full_name]},
    )
    return user


def _invalid_invitation() -> ValidationError:
    return ValidationError(
        _("This invite link is not valid. Ask your school for a new one."),
        code="invite_invalid",
    )


def _closed_invitation(status: InviteStatus) -> ValidationError:
    if status is InviteStatus.EXPIRED:
        return ValidationError(
            _("This invite link has expired. Ask your school for a new one."),
            code="invite_expired",
        )
    return ValidationError(
        _("This invite has already been used or cancelled."), code="invite_closed"
    )
