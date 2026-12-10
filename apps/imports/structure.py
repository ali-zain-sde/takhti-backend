from apps.academics.models import SchoolClass
from apps.imports.models import ImportBatch
from apps.imports.validation import ClassOption


def class_options(batch: ImportBatch) -> list[ClassOption]:
    classes = SchoolClass.unscoped.filter(campus=batch.campus).prefetch_related("sections")
    return [
        ClassOption(
            name=school_class.name,
            sections=tuple(section.name for section in school_class.sections.all()),
        )
        for school_class in classes
    ]


def field_columns(batch: ImportBatch) -> dict[str, int]:
    return {entry["field"]: entry["column"] for entry in batch.column_mapping if entry["field"]}
