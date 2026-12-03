from dataclasses import dataclass

from apps.academics.models import AcademicSession
from apps.academics.selectors import current_academic_session
from apps.tenancy.models import Campus, Organisation


@dataclass(frozen=True, slots=True)
class SchoolProfile:
    organisation: Organisation
    campus: Campus | None
    session: AcademicSession | None

    @property
    def is_complete(self) -> bool:
        return self.campus is not None and self.session is not None


def school_profile(*, organisation: Organisation) -> SchoolProfile:
    return SchoolProfile(
        organisation=organisation,
        campus=Campus.objects.filter(organisation=organisation, is_active=True)
        .order_by("created_at")
        .first(),
        session=current_academic_session(),
    )
