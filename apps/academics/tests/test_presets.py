import pytest
from django.core.exceptions import ValidationError

from apps.academics.models import ClassSubject, SchoolClass, Section, Stage, Subject
from apps.academics.presets import CLASS_PRESETS, SUBJECT_PRESETS
from apps.academics.services import apply_class_presets
from apps.academics.tests.factories import SchoolClassFactory, SubjectFactory
from apps.audit.models import AuditEvent
from apps.tenancy.tests.factories import CampusFactory

pytestmark = pytest.mark.django_db


def test_presets_cover_every_class_from_playgroup_to_second_year_in_order() -> None:
    names = [preset.name for preset in CLASS_PRESETS]
    positions = [preset.position for preset in CLASS_PRESETS]

    assert names[0] == "Playgroup"
    assert names[-1] == "Second Year"
    assert len(names) == 15
    assert positions == sorted(positions)
    assert {preset.stage for preset in CLASS_PRESETS} == set(Stage)
    assert set(SUBJECT_PRESETS) == set(Stage)


def test_applying_all_stages_builds_the_full_school() -> None:
    campus = CampusFactory.create()

    result = apply_class_presets(
        campus=campus, stages=list(Stage), sections_per_class=2, include_subjects=True
    )

    assert (result.classes, result.sections, result.subjects) == (15, 30, 14)
    class_names = list(
        SchoolClass.unscoped.filter(campus=campus)
        .order_by("position")
        .values_list("name", flat=True)
    )
    assert class_names == [preset.name for preset in CLASS_PRESETS]
    class_nine = SchoolClass.unscoped.get(campus=campus, name="Class 9")
    assert sorted(class_nine.sections.values_list("name", flat=True)) == ["A", "B"]
    assert set(class_nine.class_subjects.values_list("subject__name", flat=True)) == {
        "English",
        "Urdu",
        "Mathematics",
        "Islamiyat",
        "Pakistan Studies",
        "Physics",
        "Chemistry",
        "Biology",
        "Computer Science",
        "Translation of the Holy Quran",
    }
    event = AuditEvent.unscoped.get()
    assert event.action == "class_structure.preset_applied"
    assert event.changes["classes"] == [None, 15]


def test_applying_selected_stages_only_adds_those_classes() -> None:
    campus = CampusFactory.create()

    apply_class_presets(
        campus=campus,
        stages=[Stage.PRIMARY],
        sections_per_class=1,
        include_subjects=False,
    )

    assert SchoolClass.unscoped.filter(campus=campus).count() == 5
    assert not Subject.unscoped.exists()
    assert not ClassSubject.unscoped.exists()


def test_applying_again_adds_only_what_is_missing() -> None:
    campus = CampusFactory.create()
    apply_class_presets(
        campus=campus, stages=[Stage.PRIMARY], sections_per_class=1, include_subjects=True
    )

    result = apply_class_presets(
        campus=campus,
        stages=[Stage.PRIMARY, Stage.MIDDLE],
        sections_per_class=1,
        include_subjects=True,
    )

    assert (result.classes, result.sections, result.subjects) == (3, 3, 2)
    assert SchoolClass.unscoped.filter(campus=campus).count() == 8
    assert Subject.unscoped.filter(organisation=campus.organisation).count() == 9


def test_existing_custom_classes_are_kept() -> None:
    campus = CampusFactory.create()
    SchoolClassFactory.create(campus=campus, name="Class 1", stage=Stage.PRIMARY, position=5)

    result = apply_class_presets(
        campus=campus, stages=[Stage.PRIMARY], sections_per_class=1, include_subjects=False
    )

    assert result.classes == 4
    assert SchoolClass.unscoped.get(campus=campus, name="Class 1").position == 5


def test_existing_subjects_are_reused_and_codes_never_clash() -> None:
    campus = CampusFactory.create()
    english = SubjectFactory.create(organisation=campus.organisation, name="English", code="E1")
    SubjectFactory.create(organisation=campus.organisation, name="Arabic", code="URD")

    apply_class_presets(
        campus=campus, stages=[Stage.PRE_PRIMARY], sections_per_class=1, include_subjects=True
    )

    subjects = dict(
        Subject.unscoped.filter(organisation=campus.organisation).values_list("name", "code")
    )
    assert subjects["English"] == "E1"
    assert subjects["Urdu"] == "URD2"
    assert ClassSubject.unscoped.filter(subject=english).count() == 3


def test_classes_in_other_campuses_are_untouched() -> None:
    campus = CampusFactory.create()
    other = CampusFactory.create(organisation=campus.organisation)

    apply_class_presets(
        campus=campus, stages=[Stage.SECONDARY], sections_per_class=1, include_subjects=False
    )

    assert not SchoolClass.unscoped.filter(campus=other).exists()


@pytest.mark.parametrize(
    ("stages", "sections", "field"),
    [
        ([], 1, "stages"),
        ([Stage.PRIMARY], 0, "sections_per_class"),
        ([Stage.PRIMARY], 11, "sections_per_class"),
    ],
)
def test_invalid_requests_are_rejected_before_anything_is_created(
    stages: list[Stage], sections: int, field: str
) -> None:
    with pytest.raises(ValidationError) as error:
        apply_class_presets(
            campus=CampusFactory.create(),
            stages=stages,
            sections_per_class=sections,
            include_subjects=True,
        )

    assert field in error.value.message_dict
    assert not SchoolClass.unscoped.exists()
    assert not Section.unscoped.exists()
