from uuid import UUID

from django.db.models import Prefetch, QuerySet

from apps.academics.models import AcademicSession, ClassSubject, SchoolClass, Section
from apps.tenancy.models import Campus


def academic_sessions() -> QuerySet[AcademicSession]:
    return AcademicSession.objects.order_by("-starts_on")


def current_academic_session() -> AcademicSession | None:
    return AcademicSession.objects.filter(is_current=True).first()


def class_structure(*, campus: Campus) -> QuerySet[SchoolClass]:
    return (
        SchoolClass.objects.filter(campus=campus)
        .order_by("position", "name")
        .prefetch_related(
            Prefetch("sections", queryset=Section.objects.order_by("name")),
            Prefetch(
                "class_subjects",
                queryset=ClassSubject.objects.select_related("subject").order_by("subject__name"),
            ),
        )
    )


def section_in_scope(*, section_id: UUID, campus_id: UUID | None) -> Section | None:
    sections = Section.objects.select_related("school_class").filter(pk=section_id)
    if campus_id is not None:
        sections = sections.filter(school_class__campus_id=campus_id)
    return sections.first()
