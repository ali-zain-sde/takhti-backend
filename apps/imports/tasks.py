from uuid import UUID

from celery import shared_task
from django.db import OperationalError

from apps.imports.committing import run_student_import
from apps.tenancy.tasks import TenantTask


@shared_task(
    base=TenantTask,
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=5,
)
def commit_student_import(batch_id: str) -> None:
    run_student_import(batch_id=UUID(batch_id))
