from datetime import timedelta
from uuid import UUID

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from apps.accounts.invites import InviteStatus, hash_invite_token, invite_status
from apps.accounts.models import Membership, Role, StaffInvite, User
from apps.accounts.selectors import invitation_preview
from apps.accounts.services import (
    IssuedInvite,
    accept_staff_invite,
    change_member_role,
    invite_staff,
    remove_staff_member,
    renew_staff_invite,
    revoke_staff_invite,
)
from apps.accounts.tests.factories import DEFAULT_PASSWORD, MembershipFactory, UserFactory
from apps.audit.models import AuditEvent
from apps.conftest import SwitchRole
from apps.tenancy.models import Organisation
from apps.tenancy.tests.factories import CampusFactory, OrganisationFactory

pytestmark = pytest.mark.django_db

PHONE = "+923211234567"
NEW_PASSWORD = "quiet-river-lantern"
OWNER_ROLES = frozenset({Role.OWNER})
ADMIN_ROLES = frozenset({Role.ADMIN})


def issue(
    organisation: Organisation | None = None,
    *,
    phone: str = PHONE,
    role: Role = Role.TEACHER,
    actor_roles: frozenset[Role] = OWNER_ROLES,
) -> IssuedInvite:
    return invite_staff(
        organisation=organisation or OrganisationFactory.create(),
        phone=phone,
        full_name="Bilal Ahmed",
        role=role,
        campus=None,
        invited_by=UserFactory.create(),
        actor_roles=actor_roles,
    )


def actions(target_id: UUID) -> list[str]:
    return list(
        AuditEvent.unscoped.filter(target_id=target_id)
        .order_by("occurred_at")
        .values_list("action", flat=True)
    )


def preview_status(token: str) -> InviteStatus | None:
    preview = invitation_preview(token=token)
    return preview.status if preview else None


def test_inviting_stores_only_a_hash_of_the_token() -> None:
    issued = issue()

    invite = StaffInvite.unscoped.get()
    assert invite.token_hash == hash_invite_token(issued.token)
    assert issued.token not in invite.token_hash
    assert invite_status(invite, now=timezone.now()) is InviteStatus.PENDING
    assert actions(invite.pk) == ["staff_invite.created"]


def test_ownership_cannot_be_given_by_invite() -> None:
    with pytest.raises(ValidationError) as error:
        issue(role=Role.OWNER)

    assert error.value.message_dict == {"role": ["Ownership cannot be given through staff access."]}


def test_only_owners_invite_admins() -> None:
    with pytest.raises(PermissionDenied):
        issue(role=Role.ADMIN, actor_roles=ADMIN_ROLES)

    assert issue(role=Role.ADMIN).invite.role == Role.ADMIN
    assert issue(phone="+923331234567", actor_roles=ADMIN_ROLES).invite.role == Role.TEACHER


def test_current_staff_cannot_be_invited_again() -> None:
    membership = MembershipFactory.create(user__phone=PHONE)

    with pytest.raises(ValidationError) as error:
        issue(membership.organisation)

    assert error.value.message_dict == {"phone": ["This person already has access to your school."]}


def test_inviting_the_same_phone_again_cancels_the_earlier_invite() -> None:
    first = issue()
    second = issue(first.invite.organisation)

    first.invite.refresh_from_db()
    assert first.invite.revoked_at is not None
    assert preview_status(first.token) is InviteStatus.REVOKED
    assert preview_status(second.token) is InviteStatus.PENDING


def test_accepting_creates_the_account_and_grants_access() -> None:
    issued = issue(role=Role.ACCOUNTANT)

    user = accept_staff_invite(token=issued.token, password=NEW_PASSWORD)

    assert user.phone == PHONE
    assert user.full_name == "Bilal Ahmed"
    assert user.check_password(NEW_PASSWORD)
    membership = Membership.unscoped.get(user=user)
    assert membership.organisation_id == issued.invite.organisation_id
    assert membership.role == Role.ACCOUNTANT
    issued.invite.refresh_from_db()
    assert issued.invite.accepted_by == user
    assert actions(issued.invite.pk)[-1] == "staff_invite.accepted"
    assert actions(user.pk) == ["user.registered"]


def test_accepting_with_an_existing_account_needs_its_password() -> None:
    existing = UserFactory.create(phone=PHONE)
    issued = issue()

    with pytest.raises(ValidationError) as error:
        accept_staff_invite(token=issued.token, password=NEW_PASSWORD)
    assert error.value.message_dict == {
        "password": ["This is not the password for your existing account."]
    }

    assert accept_staff_invite(token=issued.token, password=DEFAULT_PASSWORD) == existing
    assert User.objects.filter(phone=PHONE).count() == 1


def test_new_accounts_need_a_strong_password() -> None:
    issued = issue()

    with pytest.raises(ValidationError) as error:
        accept_staff_invite(token=issued.token, password="12345")

    assert "password" in error.value.message_dict
    assert not User.objects.filter(phone=PHONE).exists()


def test_invites_are_used_once() -> None:
    issued = issue()
    accept_staff_invite(token=issued.token, password=NEW_PASSWORD)

    with pytest.raises(ValidationError) as error:
        accept_staff_invite(token=issued.token, password=NEW_PASSWORD)

    assert error.value.messages == ["This invite has already been used or cancelled."]


def test_expired_and_unknown_invites_are_refused() -> None:
    issued = issue()
    StaffInvite.unscoped.update(expires_at=timezone.now() - timedelta(seconds=1))

    with pytest.raises(ValidationError) as expired:
        accept_staff_invite(token=issued.token, password=NEW_PASSWORD)
    with pytest.raises(ValidationError) as unknown:
        accept_staff_invite(token="not-a-real-token", password=NEW_PASSWORD)

    assert expired.value.code == "invite_expired"
    assert unknown.value.code == "invite_invalid"
    assert invitation_preview(token="not-a-real-token") is None


def test_renewing_replaces_the_link_and_extends_it() -> None:
    issued = issue()
    StaffInvite.unscoped.update(expires_at=timezone.now() - timedelta(seconds=1))
    issued.invite.refresh_from_db()

    renewed = renew_staff_invite(
        invite=issued.invite, actor=issued.invite.invited_by, actor_roles=OWNER_ROLES
    )

    assert renewed.token != issued.token
    assert invitation_preview(token=issued.token) is None
    assert preview_status(renewed.token) is InviteStatus.PENDING
    assert actions(issued.invite.pk)[-1] == "staff_invite.renewed"


def test_revoked_invites_cannot_be_accepted_or_revoked_again() -> None:
    issued = issue()
    actor = issued.invite.invited_by
    revoke_staff_invite(invite=issued.invite, actor=actor, actor_roles=OWNER_ROLES)

    with pytest.raises(ValidationError):
        accept_staff_invite(token=issued.token, password=NEW_PASSWORD)
    with pytest.raises(ValidationError):
        revoke_staff_invite(invite=issued.invite, actor=actor, actor_roles=OWNER_ROLES)
    assert actions(issued.invite.pk)[-1] == "staff_invite.revoked"


def test_campus_invites_grant_campus_access() -> None:
    campus = CampusFactory.create()
    issued = invite_staff(
        organisation=campus.organisation,
        phone=PHONE,
        full_name="Bilal Ahmed",
        role=Role.TEACHER,
        campus=campus,
        invited_by=UserFactory.create(),
        actor_roles=OWNER_ROLES,
    )

    user = accept_staff_invite(token=issued.token, password=NEW_PASSWORD)

    assert Membership.unscoped.get(user=user).campus == campus


def test_owners_change_staff_roles() -> None:
    owner = MembershipFactory.create(role=Role.OWNER)
    teacher = MembershipFactory.create(organisation=owner.organisation, role=Role.TEACHER)

    change_member_role(
        membership=teacher, role=Role.ACCOUNTANT, actor=owner.user, actor_roles=OWNER_ROLES
    )

    teacher.refresh_from_db()
    assert teacher.role == Role.ACCOUNTANT
    assert actions(teacher.pk) == ["membership.role_changed"]


@pytest.mark.parametrize(
    ("target_role", "actor_roles", "message"),
    [
        (Role.OWNER, OWNER_ROLES, "An owner's access cannot be changed here."),
        (Role.ADMIN, ADMIN_ROLES, "Only an owner can manage admins."),
    ],
)
def test_protected_members_cannot_be_changed(
    target_role: Role, actor_roles: frozenset[Role], message: str
) -> None:
    actor = MembershipFactory.create(role=Role.ADMIN)
    target = MembershipFactory.create(organisation=actor.organisation, role=target_role)

    with pytest.raises(PermissionDenied) as error:
        remove_staff_member(membership=target, actor=actor.user, actor_roles=actor_roles)

    assert str(error.value) == message


def test_nobody_changes_their_own_access() -> None:
    owner = MembershipFactory.create(role=Role.ADMIN)

    with pytest.raises(PermissionDenied):
        change_member_role(
            membership=owner, role=Role.TEACHER, actor=owner.user, actor_roles=OWNER_ROLES
        )


def test_removing_a_member_revokes_access() -> None:
    owner = MembershipFactory.create(role=Role.OWNER)
    teacher = MembershipFactory.create(organisation=owner.organisation)

    remove_staff_member(membership=teacher, actor=owner.user, actor_roles=OWNER_ROLES)

    teacher.refresh_from_db()
    assert not teacher.is_active


def test_invites_are_isolated_but_links_still_resolve(as_application_role: SwitchRole) -> None:
    issued = issue()
    issue(phone="+923331234567")
    as_application_role()

    assert not StaffInvite.unscoped.exists()
    preview = invitation_preview(token=issued.token)
    assert preview is not None
    assert preview.organisation == issued.invite.organisation.name
    assert preview.has_account is False
    user = accept_staff_invite(token=issued.token, password=NEW_PASSWORD)
    assert user.phone == PHONE
