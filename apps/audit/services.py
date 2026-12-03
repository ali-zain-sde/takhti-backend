from collections.abc import Mapping
from uuid import UUID

from django.db import models

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.core.request_context import current_request_context


def record_event(
    *,
    action: str,
    actor: User | None = None,
    organisation_id: UUID | None = None,
    target: models.Model | None = None,
    changes: Mapping[str, object] | None = None,
) -> AuditEvent:
    return AuditEvent.unscoped.create(
        action=action,
        actor=actor,
        organisation_id=organisation_id,
        target_type=target._meta.label_lower if target is not None else "",
        target_id=target.pk if target is not None else None,
        changes=dict(changes or {}),
        context=_request_metadata(),
    )


def _request_metadata() -> dict[str, str]:
    context = current_request_context()
    if context is None:
        return {}
    metadata = {"request_id": context.request_id, "user_agent": context.user_agent}
    if context.ip_address:
        metadata["ip_address"] = context.ip_address
    return metadata


def changed_fields(
    before: Mapping[str, object], after: Mapping[str, object]
) -> dict[str, list[object]]:
    return {
        field: [before.get(field), value]
        for field, value in after.items()
        if before.get(field) != value
    }
