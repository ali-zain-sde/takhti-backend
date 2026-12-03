from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter

from apps.tenancy.resolution import CAMPUS_HEADER, ORGANISATION_HEADER

TENANT_PARAMETERS = [
    OpenApiParameter(
        ORGANISATION_HEADER,
        OpenApiTypes.UUID,
        OpenApiParameter.HEADER,
        description="Organisation to act in. Optional when the user belongs to one.",
    ),
    OpenApiParameter(
        CAMPUS_HEADER,
        OpenApiTypes.UUID,
        OpenApiParameter.HEADER,
        description="Campus to act in. Optional for organisation-wide staff.",
    ),
]
