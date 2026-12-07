from dataclasses import dataclass

from apps.academics.models import Stage


@dataclass(frozen=True, slots=True)
class ClassPreset:
    name: str
    stage: Stage
    position: int


@dataclass(frozen=True, slots=True)
class SubjectPreset:
    name: str
    code: str


CLASS_PRESETS: tuple[ClassPreset, ...] = tuple(
    ClassPreset(name=name, stage=stage, position=(index + 1) * 10)
    for index, (name, stage) in enumerate(
        (
            ("Playgroup", Stage.PRE_PRIMARY),
            ("Nursery", Stage.PRE_PRIMARY),
            ("Prep", Stage.PRE_PRIMARY),
            ("Class 1", Stage.PRIMARY),
            ("Class 2", Stage.PRIMARY),
            ("Class 3", Stage.PRIMARY),
            ("Class 4", Stage.PRIMARY),
            ("Class 5", Stage.PRIMARY),
            ("Class 6", Stage.MIDDLE),
            ("Class 7", Stage.MIDDLE),
            ("Class 8", Stage.MIDDLE),
            ("Class 9", Stage.SECONDARY),
            ("Class 10", Stage.SECONDARY),
            ("First Year", Stage.HIGHER_SECONDARY),
            ("Second Year", Stage.HIGHER_SECONDARY),
        )
    )
)

ENGLISH = SubjectPreset("English", "ENG")
URDU = SubjectPreset("Urdu", "URD")
MATHEMATICS = SubjectPreset("Mathematics", "MATH")
GENERAL_KNOWLEDGE = SubjectPreset("General Knowledge", "GK")
ISLAMIYAT = SubjectPreset("Islamiyat", "ISL")
GENERAL_SCIENCE = SubjectPreset("General Science", "SCI")
SOCIAL_STUDIES = SubjectPreset("Social Studies", "SST")
NAZRA_QURAN = SubjectPreset("Nazra Quran", "NQ")
TRANSLATION_OF_QURAN = SubjectPreset("Translation of the Holy Quran", "TQ")
COMPUTER_SCIENCE = SubjectPreset("Computer Science", "CS")
PAKISTAN_STUDIES = SubjectPreset("Pakistan Studies", "PST")
PHYSICS = SubjectPreset("Physics", "PHY")
CHEMISTRY = SubjectPreset("Chemistry", "CHEM")
BIOLOGY = SubjectPreset("Biology", "BIO")

SUBJECT_PRESETS: dict[Stage, tuple[SubjectPreset, ...]] = {
    Stage.PRE_PRIMARY: (ENGLISH, URDU, MATHEMATICS, GENERAL_KNOWLEDGE),
    Stage.PRIMARY: (
        ENGLISH,
        URDU,
        MATHEMATICS,
        ISLAMIYAT,
        GENERAL_SCIENCE,
        SOCIAL_STUDIES,
        NAZRA_QURAN,
    ),
    Stage.MIDDLE: (
        ENGLISH,
        URDU,
        MATHEMATICS,
        ISLAMIYAT,
        GENERAL_SCIENCE,
        SOCIAL_STUDIES,
        COMPUTER_SCIENCE,
        TRANSLATION_OF_QURAN,
    ),
    Stage.SECONDARY: (
        ENGLISH,
        URDU,
        MATHEMATICS,
        ISLAMIYAT,
        PAKISTAN_STUDIES,
        PHYSICS,
        CHEMISTRY,
        BIOLOGY,
        COMPUTER_SCIENCE,
        TRANSLATION_OF_QURAN,
    ),
    Stage.HIGHER_SECONDARY: (
        ENGLISH,
        URDU,
        ISLAMIYAT,
        PAKISTAN_STUDIES,
        PHYSICS,
        CHEMISTRY,
        BIOLOGY,
        MATHEMATICS,
        COMPUTER_SCIENCE,
    ),
}
