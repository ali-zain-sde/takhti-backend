from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics

from apps.accounts.permissions import IsMember
from apps.core.api.pagination import StandardCursorPagination
from apps.core.api.serializers import ErrorResponseSerializer
from apps.students.api.serializers import StudentFilterSerializer, StudentListItemSerializer
from apps.students.models import Student
from apps.students.selectors import StudentFilters, student_directory
from apps.tenancy.api.schema import TENANT_PARAMETERS
from apps.tenancy.permissions import require_tenant


class StudentPagination(StandardCursorPagination):
    ordering = ("full_name", "id")


@extend_schema_view(
    get=extend_schema(
        operation_id="students_list",
        parameters=[*TENANT_PARAMETERS, StudentFilterSerializer],
        responses={
            200: StudentListItemSerializer(many=True),
            400: ErrorResponseSerializer,
            401: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
        },
        tags=["students"],
    ),
)
class StudentListView(generics.ListAPIView[Student]):
    permission_classes = (IsMember,)
    serializer_class = StudentListItemSerializer
    pagination_class = StudentPagination

    def get_queryset(self) -> QuerySet[Student]:
        filters = StudentFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        values = filters.validated_data
        return student_directory(
            filters=StudentFilters(
                campus_id=require_tenant(self.request).campus_id,
                school_class_id=values.get("school_class"),
                section_id=values.get("section"),
                gender=values.get("gender", ""),
                search=values.get("search", ""),
            )
        )
