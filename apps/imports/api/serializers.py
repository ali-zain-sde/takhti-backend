from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.imports.fields import STUDENT_FIELDS, ImportField
from apps.imports.models import ImportBatch

MAXIMUM_UPLOAD_BYTES = 5 * 1024 * 1024
SAMPLE_SIZE = 5
INVALID_ROW_PREVIEW = 100


class ImportFieldSerializer(serializers.Serializer[ImportField]):
    key = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True, source="label")
    is_required = serializers.BooleanField(read_only=True, source="required")


class ColumnMatchSerializer(serializers.Serializer[dict[str, object]]):
    column = serializers.IntegerField(read_only=True)
    header = serializers.CharField(read_only=True)
    field = serializers.CharField(read_only=True, allow_null=True)
    confidence = serializers.FloatField(read_only=True)


class ImportBatchSerializer(serializers.ModelSerializer[ImportBatch]):
    columns = ColumnMatchSerializer(many=True, read_only=True, source="column_mapping")
    sample_rows = serializers.SerializerMethodField()
    available_fields = serializers.SerializerMethodField()

    class Meta:
        model = ImportBatch
        fields = (
            "id",
            "kind",
            "status",
            "file_name",
            "row_count",
            "columns",
            "sample_rows",
            "available_fields",
            "created_at",
        )
        read_only_fields = fields

    @extend_schema_field(
        serializers.ListField(child=serializers.ListField(child=serializers.CharField()))
    )
    def get_sample_rows(self, batch: ImportBatch) -> list[list[str]]:
        return list(batch.rows[:SAMPLE_SIZE])

    @extend_schema_field(ImportFieldSerializer(many=True))
    def get_available_fields(self, batch: ImportBatch) -> list[dict[str, object]]:
        return [dict(ImportFieldSerializer(field).data) for field in STUDENT_FIELDS]


class ImportUploadSerializer(serializers.Serializer[dict[str, object]]):
    file = serializers.FileField()

    def validate_file(self, file: object) -> object:
        size = getattr(file, "size", 0) or 0
        if size > MAXIMUM_UPLOAD_BYTES:
            raise serializers.ValidationError(
                _("Upload a file smaller than 5 MB."), code="file_too_large"
            )
        return file


class ImportValidationInputSerializer(serializers.Serializer[dict[str, object]]):
    mapping = serializers.DictField(
        child=serializers.IntegerField(min_value=0, allow_null=True), allow_empty=False
    )


class InvalidRowSerializer(serializers.Serializer[dict[str, object]]):
    row_number = serializers.IntegerField(read_only=True)
    cells = serializers.ListField(child=serializers.CharField(), read_only=True)
    issues = serializers.DictField(child=serializers.CharField(), read_only=True)


class ImportValidationSerializer(serializers.ModelSerializer[ImportBatch]):
    columns = ColumnMatchSerializer(many=True, read_only=True, source="column_mapping")
    invalid_row_count = serializers.SerializerMethodField()
    invalid_rows = serializers.SerializerMethodField()

    class Meta:
        model = ImportBatch
        fields = (
            "id",
            "status",
            "row_count",
            "valid_row_count",
            "invalid_row_count",
            "columns",
            "invalid_rows",
        )
        read_only_fields = fields

    def get_invalid_row_count(self, batch: ImportBatch) -> int:
        return len(batch.row_errors)

    @extend_schema_field(InvalidRowSerializer(many=True))
    def get_invalid_rows(self, batch: ImportBatch) -> list[dict[str, object]]:
        numbers = sorted(int(number) for number in batch.row_errors)[:INVALID_ROW_PREVIEW]
        return [
            {
                "row_number": number,
                "cells": batch.rows[number - 2],
                "issues": batch.row_errors[str(number)],
            }
            for number in numbers
        ]


class ImportProgressSerializer(serializers.ModelSerializer[ImportBatch]):
    class Meta:
        model = ImportBatch
        fields = (
            "id",
            "status",
            "row_count",
            "valid_row_count",
            "processed_rows",
            "created_students",
            "skipped_rows",
            "failure_reason",
        )
        read_only_fields = fields
