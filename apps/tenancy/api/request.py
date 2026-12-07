from django.utils.translation import gettext_lazy as _
from rest_framework.request import Request

from apps.tenancy.exceptions import TenantRequired
from apps.tenancy.models import Campus, Organisation
from apps.tenancy.permissions import require_tenant


def current_organisation(request: Request) -> Organisation:
    return Organisation.objects.get(pk=require_tenant(request).organisation_id)


def current_campus(request: Request) -> Campus:
    tenant = require_tenant(request)
    campuses = Campus.objects.filter(is_active=True)
    if tenant.campus_id is not None:
        return campuses.get(pk=tenant.campus_id)
    candidates = list(campuses.order_by("created_at")[:2])
    if len(candidates) == 1:
        return candidates[0]
    raise TenantRequired(_("Choose a campus to continue."), code="campus_required")
