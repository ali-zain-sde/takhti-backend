from typing import Any
from uuid import UUID

import structlog
from celery import Task

from apps.tenancy.context import Tenant, tenant_context
from apps.tenancy.database import apply_database_scope, clear_database_scope


class TenantTask(Task[Any, Any]):
    typing = False

    def __call__(self, *args: Any, organisation_id: str, **kwargs: Any) -> Any:
        organisation = UUID(organisation_id)
        structlog.contextvars.bind_contextvars(task=self.name, organisation_id=organisation_id)
        apply_database_scope(user_id=None, organisation_id=organisation)
        try:
            with tenant_context(Tenant(organisation_id=organisation)):
                return super().__call__(*args, **kwargs)
        finally:
            clear_database_scope()
            structlog.contextvars.clear_contextvars()
