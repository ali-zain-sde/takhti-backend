from datetime import date

import factory
from factory.django import DjangoModelFactory

from apps.academics.models import AcademicSession, SchoolClass, Section, Stage, Subject
from apps.tenancy.tests.factories import CampusFactory, OrganisationFactory


class AcademicSessionFactory(DjangoModelFactory[AcademicSession]):
    class Meta:
        model = AcademicSession

    organisation = factory.SubFactory(OrganisationFactory)
    starts_on = date(2026, 4, 1)
    ends_on = date(2027, 3, 31)
    name = "2026-27"


class SchoolClassFactory(DjangoModelFactory[SchoolClass]):
    class Meta:
        model = SchoolClass

    campus = factory.SubFactory(CampusFactory)
    organisation = factory.SelfAttribute("campus.organisation")
    name = factory.Sequence(lambda number: f"Class {number}")
    stage = Stage.PRIMARY
    position = factory.Sequence(lambda number: (number + 1) * 10)


class SectionFactory(DjangoModelFactory[Section]):
    class Meta:
        model = Section

    school_class = factory.SubFactory(SchoolClassFactory)
    organisation = factory.SelfAttribute("school_class.organisation")
    name = factory.Sequence(lambda number: f"S{number}")


class SubjectFactory(DjangoModelFactory[Subject]):
    class Meta:
        model = Subject

    organisation = factory.SubFactory(OrganisationFactory)
    name = factory.Sequence(lambda number: f"Subject {number}")
    code = factory.Sequence(lambda number: f"SUB{number}")
