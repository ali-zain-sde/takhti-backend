from django.db.models import QuerySet

from apps.academics.models import AcademicSession


def academic_sessions() -> QuerySet[AcademicSession]:
    return AcademicSession.objects.order_by("-starts_on")


def current_academic_session() -> AcademicSession | None:
    return AcademicSession.objects.filter(is_current=True).first()
