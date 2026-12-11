from typing import ClassVar

from django.utils.translation import gettext_lazy as _
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.accounts.api.request import current_user
from apps.accounts.models import Role
from apps.accounts.selectors import organisation_wide_roles
from apps.tenancy.permissions import RequiresTenant, require_tenant


class HasRole(RequiresTenant):
    allowed_roles: ClassVar[frozenset[Role]] = frozenset()
    message = _("Your role does not allow this action.")
    code = "role_required"

    def has_permission(self, request: Request, view: APIView) -> bool:
        if not super().has_permission(request, view):
            return False
        return bool(require_tenant(request).roles & self.allowed_roles)


class IsMember(HasRole):
    allowed_roles = frozenset(Role)


class IsOwner(HasRole):
    allowed_roles = frozenset({Role.OWNER})


class CanManageSchool(HasRole):
    allowed_roles = frozenset({Role.OWNER, Role.ADMIN})


class CanManageFinance(HasRole):
    allowed_roles = frozenset({Role.OWNER, Role.ADMIN, Role.ACCOUNTANT})


class CanRecordAcademics(HasRole):
    allowed_roles = frozenset({Role.OWNER, Role.ADMIN, Role.TEACHER})


class CanManageStaff(CanManageSchool):
    message = _("Only school-wide owners and admins can manage staff.")

    def has_permission(self, request: Request, view: APIView) -> bool:
        if not super().has_permission(request, view):
            return False
        roles = organisation_wide_roles(
            user_id=current_user(request).pk,
            organisation_id=require_tenant(request).organisation_id,
        )
        return bool(roles & self.allowed_roles)
