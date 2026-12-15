import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.tests.factories import UserFactory
from apps.students.tests.factories import GuardianFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client: Client) -> Client:
    client.force_login(UserFactory.create(is_staff=True, is_superuser=True))
    return client


def test_families_are_listed_read_only_with_guardians(admin_client: Client) -> None:
    guardian = GuardianFactory.create(full_name="Ayesha Bibi", cnic="35202-1234567-1")

    listing = admin_client.get(reverse("admin:students_family_changelist"))
    detail = admin_client.get(reverse("admin:students_family_change", args=[guardian.family_id]))
    add = admin_client.get(reverse("admin:students_family_add"))

    assert listing.status_code == 200
    assert detail.status_code == 200
    assert "Ayesha Bibi" in detail.content.decode()
    assert "35202-1234567-1" not in detail.content.decode()
    assert add.status_code == 403
