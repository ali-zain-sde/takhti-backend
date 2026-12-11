import pytest
from django.conf import settings
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Membership, Role, StaffInvite
from apps.accounts.services import IssuedInvite, invite_staff
from apps.accounts.tests.factories import MembershipFactory
from apps.tenancy.models import Organisation
from apps.tenancy.tests.factories import CampusFactory

pytestmark = pytest.mark.django_db

DIRECTORY_URL = reverse("staff:directory")
INVITES_URL = reverse("staff:invites")
PREVIEW_URL = reverse("staff:invitation-preview")
ACCEPTANCE_URL = reverse("staff:invitation-acceptance")
ME_URL = reverse("auth:me")
CSRF_URL = reverse("auth:csrf")
PHONE = "+923211234567"
NEW_PASSWORD = "quiet-river-lantern"


def signed_in(membership: Membership) -> APIClient:
    client = APIClient()
    client.force_login(membership.user)
    return client


def owner_client() -> tuple[APIClient, Membership]:
    owner = MembershipFactory.create(role=Role.OWNER)
    return signed_in(owner), owner


def issue(owner: Membership, phone: str = PHONE) -> IssuedInvite:
    return invite_staff(
        organisation=owner.organisation,
        phone=phone,
        full_name="Bilal Ahmed",
        role=Role.TEACHER,
        campus=None,
        invited_by=owner.user,
        actor_roles=frozenset({Role.OWNER}),
    )


def add_staff(organisation: Organisation, count: int) -> None:
    for _ in range(count):
        MembershipFactory.create(organisation=organisation)


def anonymous_with_csrf() -> tuple[APIClient, dict[str, str]]:
    client = APIClient(enforce_csrf_checks=True)
    client.get(CSRF_URL)
    return client, {"X-CSRFToken": client.cookies[settings.CSRF_COOKIE_NAME].value}


def test_managers_see_members_and_open_invites() -> None:
    client, owner = owner_client()
    issued = issue(owner)

    response = client.get(DIRECTORY_URL)

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert [member["user"]["phone"] for member in body["members"]] == [owner.user.phone]
    assert body["members"][0]["role"] == "owner"
    assert body["invites"] == [
        {
            "id": str(issued.invite.pk),
            "full_name": "Bilal Ahmed",
            "phone": PHONE,
            "role": "teacher",
            "campus": None,
            "status": "pending",
            "invited_by": owner.user.full_name,
            "expires_at": body["invites"][0]["expires_at"],
            "created_at": body["invites"][0]["created_at"],
        }
    ]


def test_directory_query_count_does_not_grow_with_staff() -> None:
    def count(staff: int) -> int:
        client, owner = owner_client()
        add_staff(owner.organisation, staff)
        issue(owner, phone=f"+9232{staff:08d}")
        with CaptureQueriesContext(connection) as queries:
            client.get(DIRECTORY_URL)
        return len(queries)

    assert count(1) == count(6)


@pytest.mark.parametrize("role", [Role.TEACHER, Role.ACCOUNTANT])
def test_other_roles_cannot_manage_staff(role: Role) -> None:
    membership = MembershipFactory.create(role=role)

    response = signed_in(membership).get(DIRECTORY_URL)

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_campus_admins_cannot_manage_staff() -> None:
    campus = CampusFactory.create()
    admin = MembershipFactory.create(
        organisation=campus.organisation, campus=campus, role=Role.ADMIN
    )

    response = signed_in(admin).get(DIRECTORY_URL)

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json()["error"]["message"] == (
        "Only school-wide owners and admins can manage staff."
    )


def test_inviting_returns_a_one_time_link() -> None:
    client, _ = owner_client()

    response = client.post(
        INVITES_URL, {"phone": "0321 1234567", "full_name": "Bilal Ahmed", "role": "accountant"}
    )

    assert response.status_code == status.HTTP_201_CREATED
    body = response.json()
    assert body["invite"]["phone"] == PHONE
    assert body["invite"]["role"] == "accountant"
    prefix = f"{settings.FRONTEND_URL}/invite#"
    assert body["invite_url"].startswith(prefix)
    assert len(body["invite_url"]) > len(prefix) + 20


def test_inviting_to_another_school_campus_is_refused() -> None:
    client, _ = owner_client()
    other_campus = CampusFactory.create()

    response = client.post(
        INVITES_URL,
        {
            "phone": PHONE,
            "full_name": "Bilal Ahmed",
            "role": "teacher",
            "campus_id": str(other_campus.pk),
        },
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["field_errors"] == {
        "campus_id": ["Choose a campus of your school."]
    }


def test_admins_are_told_why_they_cannot_invite_admins() -> None:
    admin = MembershipFactory.create(role=Role.ADMIN)

    response = signed_in(admin).post(
        INVITES_URL, {"phone": PHONE, "full_name": "Bilal Ahmed", "role": "admin"}
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json()["error"]["message"] == "Only an owner can manage admins."


def test_invites_are_renewed_and_cancelled() -> None:
    client, owner = owner_client()
    issued = issue(owner)
    link_url = reverse("staff:invite-link", args=[issued.invite.pk])
    detail_url = reverse("staff:invite-detail", args=[issued.invite.pk])

    renewed = client.post(link_url)
    cancelled = client.delete(detail_url)

    assert renewed.status_code == status.HTTP_200_OK
    assert not renewed.json()["invite_url"].endswith(issued.token)
    assert cancelled.status_code == status.HTTP_204_NO_CONTENT
    assert client.get(DIRECTORY_URL).json()["invites"] == []


def test_invites_of_other_schools_are_not_found() -> None:
    client, _ = owner_client()
    _, other_owner = owner_client()
    issued = issue(other_owner)

    response = client.delete(reverse("staff:invite-detail", args=[issued.invite.pk]))

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert StaffInvite.unscoped.get().revoked_at is None


def test_members_roles_change_and_access_is_removed() -> None:
    client, owner = owner_client()
    teacher = MembershipFactory.create(organisation=owner.organisation)
    url = reverse("staff:member-detail", args=[teacher.pk])

    changed = client.patch(url, {"role": "accountant"})
    removed = client.delete(url)

    assert changed.status_code == status.HTTP_200_OK
    assert changed.json()["role"] == "accountant"
    assert removed.status_code == status.HTTP_204_NO_CONTENT
    teacher.refresh_from_db()
    assert not teacher.is_active


def test_owners_cannot_remove_themselves() -> None:
    client, owner = owner_client()

    response = client.delete(reverse("staff:member-detail", args=[owner.pk]))

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json()["error"]["message"] == "You cannot change your own access."


def test_invitation_preview_describes_the_invite() -> None:
    _, owner = owner_client()
    issued = issue(owner)
    client, headers = anonymous_with_csrf()

    response = client.post(PREVIEW_URL, {"token": issued.token}, headers=headers)

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {
        "organisation": owner.organisation.name,
        "campus": None,
        "full_name": "Bilal Ahmed",
        "phone": PHONE,
        "role": "teacher",
        "status": "pending",
        "has_account": False,
        "expires_at": response.json()["expires_at"],
    }


def test_unknown_invitation_links_are_not_found() -> None:
    client, headers = anonymous_with_csrf()

    response = client.post(PREVIEW_URL, {"token": "not-a-real-token"}, headers=headers)

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["error"]["code"] == "invite_invalid"


def test_accepting_requires_csrf() -> None:
    _, owner = owner_client()
    issued = issue(owner)

    response = APIClient(enforce_csrf_checks=True).post(
        ACCEPTANCE_URL, {"token": issued.token, "password": NEW_PASSWORD}
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_accepting_signs_the_new_staff_member_in() -> None:
    _, owner = owner_client()
    issued = issue(owner)
    client, headers = anonymous_with_csrf()

    response = client.post(
        ACCEPTANCE_URL, {"token": issued.token, "password": NEW_PASSWORD}, headers=headers
    )

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["phone"] == PHONE
    assert [membership["role"] for membership in body["memberships"]] == ["teacher"]
    assert client.get(ME_URL).status_code == status.HTTP_200_OK


def test_weak_passwords_are_reported_on_the_field() -> None:
    _, owner = owner_client()
    issued = issue(owner)
    client, headers = anonymous_with_csrf()

    response = client.post(
        ACCEPTANCE_URL, {"token": issued.token, "password": "12345"}, headers=headers
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "password" in response.json()["error"]["field_errors"]
