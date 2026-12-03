from datetime import timedelta

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.db import DateRange
from apps.core.models import BaseModel
from apps.tenancy.managers import TenantManager
from apps.tenancy.models import Organisation

MAXIMUM_SESSION_LENGTH = timedelta(days=548)


class AcademicSession(BaseModel):
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="academic_sessions",
        verbose_name=_("organisation"),
    )
    name = models.CharField(_("name"), max_length=32)
    starts_on = models.DateField(_("starts on"))
    ends_on = models.DateField(_("ends on"))
    is_current = models.BooleanField(_("current"), default=False)

    unscoped = models.Manager["AcademicSession"]()
    objects = TenantManager["AcademicSession"](tenant_field="organisation_id")

    class Meta:
        default_manager_name = "unscoped"
        verbose_name = _("academic session")
        verbose_name_plural = _("academic sessions")
        ordering = ("-starts_on",)
        constraints = (
            models.UniqueConstraint(
                fields=("organisation", "name"),
                name="academics_session_unique_name",
                violation_error_message=_("A session with this name already exists."),
            ),
            models.UniqueConstraint(
                fields=("organisation",),
                condition=models.Q(is_current=True),
                name="academics_session_one_current",
            ),
            models.CheckConstraint(
                condition=models.Q(ends_on__gt=models.F("starts_on")),
                name="academics_session_ends_after_start",
                violation_error_message=_("A session must end after it starts."),
            ),
            models.CheckConstraint(
                condition=~models.Q(name=""),
                name="academics_session_name_not_blank",
            ),
            ExclusionConstraint(
                name="academics_session_no_overlap",
                expressions=(
                    ("organisation", RangeOperators.EQUAL),
                    (
                        DateRange("starts_on", "ends_on", models.Value("[]")),
                        RangeOperators.OVERLAPS,
                    ),
                ),
                violation_error_message=_("This session overlaps another session."),
            ),
        )

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        if not (self.starts_on and self.ends_on):
            return
        if self.ends_on <= self.starts_on:
            raise ValidationError(
                {"ends_on": _("A session must end after it starts.")},
                code="session_ends_before_start",
            )
        if self.ends_on - self.starts_on > MAXIMUM_SESSION_LENGTH:
            raise ValidationError(
                {"ends_on": _("A session cannot be longer than 18 months.")},
                code="session_too_long",
            )
