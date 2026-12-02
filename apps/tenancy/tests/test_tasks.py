import pytest
from celery import shared_task
from django.db import connection

from apps.tenancy.context import current_tenant
from apps.tenancy.models import Campus
from apps.tenancy.tasks import TenantTask
from apps.tenancy.tests.factories import CampusFactory

pytestmark = pytest.mark.django_db


def database_organisation() -> str:
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('app.organisation_id', true)")
        row = cursor.fetchone()
    assert row is not None
    return row[0] or ""


@shared_task(base=TenantTask)
def observe_tenant(label: str) -> dict[str, object]:
    tenant = current_tenant()
    return {
        "label": label,
        "tenant": str(tenant.organisation_id) if tenant else None,
        "database": database_organisation(),
        "campuses": list(Campus.objects.values_list("slug", flat=True)),
    }


@shared_task(base=TenantTask)
def fail_inside_tenant() -> None:
    raise RuntimeError("boom")


def test_tasks_run_inside_their_tenant() -> None:
    own = CampusFactory.create(slug="own")
    CampusFactory.create(slug="other")

    result = observe_tenant.apply(
        args=("roll-forward",), kwargs={"organisation_id": str(own.organisation_id)}
    ).get()

    assert result == {
        "label": "roll-forward",
        "tenant": str(own.organisation_id),
        "database": str(own.organisation_id),
        "campuses": ["own"],
    }


def test_tenant_scope_is_cleared_after_the_task() -> None:
    campus = CampusFactory.create()

    observe_tenant.delay("once", organisation_id=str(campus.organisation_id))

    assert current_tenant() is None
    assert database_organisation() == ""


def test_tenant_scope_is_cleared_when_the_task_fails() -> None:
    campus = CampusFactory.create()

    with pytest.raises(RuntimeError, match="boom"):
        fail_inside_tenant.delay(organisation_id=str(campus.organisation_id))

    assert current_tenant() is None
    assert database_organisation() == ""


def test_tasks_refuse_to_run_without_a_tenant() -> None:
    with pytest.raises(TypeError, match="organisation_id"):
        observe_tenant.delay("orphan")
