from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel
from apps.tenancy.managers import TenantManager
from apps.tenancy.models import Campus, Organisation


class ImportKind(models.TextChoices):
    STUDENTS = "students", _("Students")


class ImportStatus(models.TextChoices):
    UPLOADED = "uploaded", _("Uploaded")
    VALIDATED = "validated", _("Validated")
    QUEUED = "queued", _("Queued")
    COMMITTING = "committing", _("Importing")
    COMPLETED = "completed", _("Completed")
    FAILED = "failed", _("Failed")


class ImportBatch(BaseModel):
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="import_batches",
        verbose_name=_("organisation"),
    )
    campus = models.ForeignKey(
        Campus, on_delete=models.PROTECT, related_name="import_batches", verbose_name=_("campus")
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="import_batches",
        null=True,
        verbose_name=_("created by"),
    )
    kind = models.CharField(_("kind"), max_length=16, choices=ImportKind.choices)
    status = models.CharField(_("status"), max_length=16, choices=ImportStatus.choices)
    file_name = models.CharField(_("file name"), max_length=255)
    headers = models.JSONField(_("headers"), default=list)
    rows = models.JSONField(_("rows"), default=list)
    column_mapping = models.JSONField(_("column mapping"), default=list)
    row_count = models.PositiveIntegerField(_("row count"))
    valid_row_count = models.PositiveIntegerField(_("valid row count"), default=0)
    row_errors = models.JSONField(_("row errors"), default=dict)
    processed_rows = models.PositiveIntegerField(_("processed rows"), default=0)
    created_students = models.PositiveIntegerField(_("created students"), default=0)
    skipped_rows = models.PositiveIntegerField(_("skipped rows"), default=0)
    failure_reason = models.CharField(_("failure reason"), max_length=255, blank=True)

    unscoped = models.Manager["ImportBatch"]()
    objects = TenantManager["ImportBatch"](tenant_field="organisation_id")

    class Meta:
        default_manager_name = "unscoped"
        verbose_name = _("import batch")
        verbose_name_plural = _("import batches")
        ordering = ("-created_at",)
        constraints = (
            models.CheckConstraint(
                condition=models.Q(kind__in=ImportKind.values), name="imports_batch_kind_valid"
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=ImportStatus.values),
                name="imports_batch_status_valid",
            ),
        )

    def __str__(self) -> str:
        return self.file_name
