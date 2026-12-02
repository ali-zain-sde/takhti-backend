import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.tests.factories import UserFactory
from apps.audit.services import record_event

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client: Client) -> Client:
    client.force_login(UserFactory.create(is_staff=True, is_superuser=True))
    return client


def test_audit_log_is_listed_read_only(admin_client: Client) -> None:
    event = record_event(action="user.logged_in")

    listing = admin_client.get(reverse("admin:audit_auditevent_changelist"))
    detail = admin_client.get(reverse("admin:audit_auditevent_change", args=[event.pk]))
    add = admin_client.get(reverse("admin:audit_auditevent_add"))

    assert listing.status_code == 200
    assert detail.status_code == 200
    assert add.status_code == 403
