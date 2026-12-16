from rest_framework import serializers

from apps.academics.models import SchoolClass, Section
from apps.students.models import Family, Gender, Student


class StudentFilterSerializer(serializers.Serializer[dict[str, object]]):
    school_class = serializers.UUIDField(required=False)
    section = serializers.UUIDField(required=False)
    gender = serializers.ChoiceField(choices=Gender.choices, required=False)
    search = serializers.CharField(required=False, max_length=100, trim_whitespace=True)


class StudentSectionSerializer(serializers.ModelSerializer[Section]):
    class Meta:
        model = Section
        fields = ("id", "name")
        read_only_fields = fields


class StudentClassSerializer(serializers.ModelSerializer[SchoolClass]):
    class Meta:
        model = SchoolClass
        fields = ("id", "name")
        read_only_fields = fields


class StudentFamilySerializer(serializers.ModelSerializer[Family]):
    class Meta:
        model = Family
        fields = ("id", "father_name", "father_phone")
        read_only_fields = fields


class StudentListItemSerializer(serializers.ModelSerializer[Student]):
    school_class = StudentClassSerializer(source="section.school_class", read_only=True)
    section = StudentSectionSerializer(read_only=True)
    family = StudentFamilySerializer(read_only=True)

    class Meta:
        model = Student
        fields = (
            "id",
            "full_name",
            "admission_number",
            "gender",
            "date_of_birth",
            "admission_date",
            "school_class",
            "section",
            "family",
        )
        read_only_fields = fields
