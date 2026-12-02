from django.contrib import admin
from django.http import HttpRequest

from apps.audit.models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin[AuditEvent]):
    list_display = ("occurred_at", "action", "organisation", "actor", "target_type")
    list_filter = ("action",)
    search_fields = ("action", "target_type", "organisation__name", "actor__full_name")
    list_select_related = ("organisation", "actor")
    date_hierarchy = "occurred_at"
    readonly_fields = (
        "id",
        "occurred_at",
        "organisation",
        "actor",
        "action",
        "target_type",
        "target_id",
        "changes",
        "context",
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: AuditEvent | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: AuditEvent | None = None) -> bool:
        return False
