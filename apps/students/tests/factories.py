import factory
from factory.django import DjangoModelFactory

from apps.academics.tests.factories import SectionFactory
from apps.students.models import Family, Guardian, GuardianRelation, Student
from apps.tenancy.tests.factories import OrganisationFactory


class FamilyFactory(DjangoModelFactory[Family]):
    class Meta:
        model = Family

    organisation = factory.SubFactory(OrganisationFactory)
    father_phone = factory.Sequence(lambda number: f"+92333{number:07d}")
    father_name = factory.Sequence(lambda number: f"Father {number}")


class StudentFactory(DjangoModelFactory[Student]):
    class Meta:
        model = Student

    section = factory.SubFactory(SectionFactory)
    organisation = factory.SelfAttribute("section.organisation")
    campus = factory.SelfAttribute("section.school_class.campus")
    family = factory.SubFactory(FamilyFactory, organisation=factory.SelfAttribute("..organisation"))
    full_name = factory.Sequence(lambda number: f"Student {number}")


class GuardianFactory(DjangoModelFactory[Guardian]):
    class Meta:
        model = Guardian

    family = factory.SubFactory(FamilyFactory)
    organisation = factory.SelfAttribute("family.organisation")
    relation = GuardianRelation.MOTHER
    full_name = factory.Sequence(lambda number: f"Guardian {number}")
    phone = factory.Sequence(lambda number: f"+92345{number:07d}")
