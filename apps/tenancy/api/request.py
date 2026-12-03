from rest_framework.request import Request

from apps.tenancy.models import Organisation
from apps.tenancy.permissions import require_tenant


def current_organisation(request: Request) -> Organisation:
    return Organisation.objects.get(pk=require_tenant(request).organisation_id)
