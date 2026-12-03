from rest_framework import serializers

from apps.academics.api.serializers import AcademicSessionSerializer
from apps.onboarding.selectors import SchoolProfile
from apps.tenancy.models import Campus, Province


class ProfileCampusSerializer(serializers.ModelSerializer[Campus]):
    class Meta:
        model = Campus
        fields = ("id", "name", "province", "city")
        read_only_fields = fields


class SchoolProfileSerializer(serializers.Serializer[SchoolProfile]):
    school_name = serializers.CharField(source="organisation.name", read_only=True)
    campus = ProfileCampusSerializer(read_only=True, allow_null=True)
    session = AcademicSessionSerializer(read_only=True, allow_null=True)
    is_complete = serializers.BooleanField(read_only=True)


class SchoolProfileInputSerializer(serializers.Serializer[dict[str, object]]):
    school_name = serializers.CharField(max_length=150)
    campus_name = serializers.CharField(max_length=150)
    province = serializers.ChoiceField(choices=Province.choices)
    city = serializers.CharField(max_length=80)
    session_starts_on = serializers.DateField()
    session_ends_on = serializers.DateField()
