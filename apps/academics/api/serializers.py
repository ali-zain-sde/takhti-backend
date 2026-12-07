from rest_framework import serializers

from apps.academics.models import (
    AcademicSession,
    ClassSubject,
    SchoolClass,
    Section,
    Stage,
)
from apps.tenancy.models import Campus


class AcademicSessionSerializer(serializers.ModelSerializer[AcademicSession]):
    class Meta:
        model = AcademicSession
        fields = ("id", "name", "starts_on", "ends_on", "is_current")
        read_only_fields = fields


class AcademicSessionInputSerializer(serializers.Serializer[dict[str, object]]):
    name = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")
    starts_on = serializers.DateField()
    ends_on = serializers.DateField()
    make_current = serializers.BooleanField(required=False, default=False)


class SectionSerializer(serializers.ModelSerializer[Section]):
    class Meta:
        model = Section
        fields = ("id", "name", "capacity")
        read_only_fields = fields


class ClassSubjectSerializer(serializers.ModelSerializer[ClassSubject]):
    id = serializers.UUIDField(source="subject.id", read_only=True)
    name = serializers.CharField(source="subject.name", read_only=True)
    code = serializers.CharField(source="subject.code", read_only=True)

    class Meta:
        model = ClassSubject
        fields = ("id", "name", "code")
        read_only_fields = fields


class SchoolClassSerializer(serializers.ModelSerializer[SchoolClass]):
    sections = SectionSerializer(many=True, read_only=True)
    subjects = ClassSubjectSerializer(many=True, read_only=True, source="class_subjects")

    class Meta:
        model = SchoolClass
        fields = ("id", "name", "stage", "position", "sections", "subjects")
        read_only_fields = fields


class ClassStructureCampusSerializer(serializers.ModelSerializer[Campus]):
    class Meta:
        model = Campus
        fields = ("id", "name")
        read_only_fields = fields


class ClassStructureSerializer(serializers.Serializer[dict[str, object]]):
    campus = ClassStructureCampusSerializer(read_only=True)
    classes = SchoolClassSerializer(many=True, read_only=True)


class ClassPresetInputSerializer(serializers.Serializer[dict[str, object]]):
    stages = serializers.ListField(child=serializers.ChoiceField(choices=Stage.choices))
    sections_per_class = serializers.IntegerField()
    include_subjects = serializers.BooleanField(required=False, default=True)


class ClassInputSerializer(serializers.Serializer[dict[str, object]]):
    name = serializers.CharField(max_length=40)
    stage = serializers.ChoiceField(choices=Stage.choices)


class ClassRenameSerializer(serializers.Serializer[dict[str, object]]):
    name = serializers.CharField(max_length=40)


class SectionInputSerializer(serializers.Serializer[dict[str, object]]):
    name = serializers.CharField(max_length=24, required=False, allow_blank=True, default="")


class SectionUpdateSerializer(serializers.Serializer[dict[str, object]]):
    name = serializers.CharField(max_length=24)
    capacity = serializers.IntegerField(min_value=1, max_value=200, allow_null=True)
