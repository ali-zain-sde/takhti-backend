from collections.abc import Mapping

from rest_framework import serializers

from apps.academics.models import SchoolClass, Section
from apps.core.identity import mask_identity_number
from apps.students.models import (
    AdmissionNumberChange,
    Family,
    Gender,
    Guardian,
    Student,
    StudentStatus,
)
from apps.tenancy.models import Campus


class StudentFilterSerializer(serializers.Serializer[dict[str, object]]):
    school_class = serializers.UUIDField(required=False)
    section = serializers.UUIDField(required=False)
    gender = serializers.ChoiceField(choices=Gender.choices, required=False)
    search = serializers.CharField(required=False, max_length=100, trim_whitespace=True)
    status = serializers.ChoiceField(
        choices=StudentStatus.choices, required=False, default=StudentStatus.ENROLLED
    )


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
            "status",
            "school_class",
            "section",
            "family",
        )
        read_only_fields = fields


class StudentCampusSerializer(serializers.ModelSerializer[Campus]):
    class Meta:
        model = Campus
        fields = ("id", "name")
        read_only_fields = fields


class GuardianSerializer(serializers.ModelSerializer[Guardian]):
    class Meta:
        model = Guardian
        fields = ("id", "relation", "full_name", "phone", "receives_messages")
        read_only_fields = fields


class FamilyProfileSerializer(serializers.ModelSerializer[Family]):
    father_cnic = serializers.SerializerMethodField()
    guardians = GuardianSerializer(many=True, read_only=True)

    class Meta:
        model = Family
        fields = (
            "id",
            "father_name",
            "father_phone",
            "father_cnic",
            "father_occupation",
            "address",
            "guardians",
        )
        read_only_fields = fields

    def get_father_cnic(self, family: Family) -> str:
        return _identity_for(self.context, family.father_cnic)


class AdmissionNumberChangeSerializer(serializers.ModelSerializer[AdmissionNumberChange]):
    changed_by = serializers.CharField(
        source="changed_by.full_name", read_only=True, allow_null=True, default=None
    )
    changed_at = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = AdmissionNumberChange
        fields = ("id", "previous_number", "new_number", "reason", "changed_by", "changed_at")
        read_only_fields = fields


class StudentProfileSerializer(serializers.ModelSerializer[Student]):
    campus = StudentCampusSerializer(read_only=True)
    school_class = StudentClassSerializer(source="section.school_class", read_only=True)
    section = StudentSectionSerializer(read_only=True)
    family = FamilyProfileSerializer(read_only=True)
    form_b_number = serializers.SerializerMethodField()
    admission_number_history = AdmissionNumberChangeSerializer(
        source="admission_number_changes", many=True, read_only=True
    )

    class Meta:
        model = Student
        fields = (
            "id",
            "full_name",
            "admission_number",
            "gender",
            "date_of_birth",
            "admission_date",
            "form_b_number",
            "religion",
            "previous_school",
            "status",
            "withdrawn_on",
            "withdrawal_reason",
            "campus",
            "school_class",
            "section",
            "family",
            "admission_number_history",
        )
        read_only_fields = fields

    def get_form_b_number(self, student: Student) -> str:
        return _identity_for(self.context, student.form_b_number)


class AdmissionNumberInputSerializer(serializers.Serializer[dict[str, str]]):
    admission_number = serializers.CharField(max_length=20, trim_whitespace=True)
    reason = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default="", trim_whitespace=True
    )


class AdmissionInputSerializer(serializers.Serializer[dict[str, object]]):
    full_name = serializers.CharField(max_length=150)
    section = serializers.UUIDField()
    gender = serializers.ChoiceField(choices=Gender.choices, required=False)
    date_of_birth = serializers.DateField(required=False, allow_null=True, default=None)
    admission_date = serializers.DateField(required=False, allow_null=True, default=None)
    admission_number = serializers.CharField(
        max_length=20, required=False, allow_blank=True, default=""
    )
    form_b_number = serializers.CharField(
        max_length=20, required=False, allow_blank=True, default=""
    )
    religion = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    previous_school = serializers.CharField(
        max_length=150, required=False, allow_blank=True, default=""
    )
    father_phone = serializers.CharField(max_length=20)
    father_name = serializers.CharField(max_length=150)
    father_cnic = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    father_occupation = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    address = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class WithdrawalInputSerializer(serializers.Serializer[dict[str, object]]):
    withdrawn_on = serializers.DateField()
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


def _identity_for(context: Mapping[str, object], value: str) -> str:
    return value if context.get("reveal_identity") else mask_identity_number(value)
