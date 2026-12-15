from django.contrib import admin
from django.http import HttpRequest

from apps.students.models import Family, Guardian


class GuardianInline(admin.TabularInline[Guardian, Family]):
    model = Guardian
    fields = ("relation", "full_name", "phone", "receives_messages")
    readonly_fields = fields
    extra = 0

    def has_add_permission(self, request: HttpRequest, obj: Family | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Family | None = None) -> bool:
        return False


@admin.register(Family)
class FamilyAdmin(admin.ModelAdmin[Family]):
    list_display = ("father_name", "father_phone", "organisation")
    search_fields = ("father_name", "father_phone", "organisation__name")
    list_select_related = ("organisation",)
    fields = ("organisation", "father_name", "father_phone", "address")
    readonly_fields = fields
    inlines = (GuardianInline,)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Family | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Family | None = None) -> bool:
        return False
