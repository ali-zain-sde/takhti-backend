from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import UUIDPrimaryKeyModel
from apps.tenancy.managers import TenantManager
from apps.tenancy.models import Organisation

ACTION_PATTERN = r"^[a-z_]+\.[a-z_]+$"


class AuditEvent(UUIDPrimaryKeyModel):
    occurred_at = models.DateTimeField(_("occurred at"), auto_now_add=True)
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="audit_events",
        null=True,
        blank=True,
        verbose_name=_("organisation"),
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="audit_events",
        null=True,
        blank=True,
        verbose_name=_("actor"),
    )
    action = models.CharField(_("action"), max_length=64)
    target_type = models.CharField(_("target type"), max_length=64, blank=True)
    target_id = models.UUIDField(_("target id"), null=True, blank=True)
    changes = models.JSONField(_("changes"), default=dict, blank=True, encoder=DjangoJSONEncoder)
    context = models.JSONField(_("context"), default=dict, blank=True, encoder=DjangoJSONEncoder)

    unscoped = models.Manager["AuditEvent"]()
    objects = TenantManager["AuditEvent"](tenant_field="organisation_id")

    class Meta:
        default_manager_name = "unscoped"
        verbose_name = _("audit event")
        verbose_name_plural = _("audit events")
        ordering = ("-occurred_at",)
        indexes = (
            models.Index(fields=("organisation", "-occurred_at"), name="audit_event_org_time_idx"),
            models.Index(fields=("target_type", "target_id"), name="audit_event_target_idx"),
        )
        constraints = (
            models.CheckConstraint(
                condition=models.Q(action__regex=ACTION_PATTERN),
                name="audit_event_action_format",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(target_type="", target_id__isnull=True)
                    | (~models.Q(target_type="") & models.Q(target_id__isnull=False))
                ),
                name="audit_event_target_complete",
            ),
        )

    def __str__(self) -> str:
        return f"{self.action} at {self.occurred_at:%Y-%m-%d %H:%M:%S}"
