from datetime import date

import factory
from factory.django import DjangoModelFactory

from apps.academics.models import AcademicSession
from apps.tenancy.tests.factories import OrganisationFactory


class AcademicSessionFactory(DjangoModelFactory[AcademicSession]):
    class Meta:
        model = AcademicSession

    organisation = factory.SubFactory(OrganisationFactory)
    starts_on = date(2026, 4, 1)
    ends_on = date(2027, 3, 31)
    name = "2026-27"
