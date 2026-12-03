from django.contrib import admin
from django.http import HttpRequest

from apps.academics.models import AcademicSession


@admin.register(AcademicSession)
class AcademicSessionAdmin(admin.ModelAdmin[AcademicSession]):
    list_display = ("name", "organisation", "starts_on", "ends_on", "is_current")
    list_filter = ("is_current",)
    search_fields = ("name", "organisation__name")
    list_select_related = ("organisation",)
    readonly_fields = ("id", "organisation", "name", "starts_on", "ends_on", "is_current")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: AcademicSession | None = None
    ) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: AcademicSession | None = None
    ) -> bool:
        return False
