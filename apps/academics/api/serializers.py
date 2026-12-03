from rest_framework import serializers

from apps.academics.models import AcademicSession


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
