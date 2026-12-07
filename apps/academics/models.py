from datetime import timedelta

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.db import DateRange
from apps.core.models import BaseModel
from apps.tenancy.managers import TenantManager
from apps.tenancy.models import Campus, Organisation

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


class Stage(models.TextChoices):
    PRE_PRIMARY = "pre_primary", _("Pre-primary")
    PRIMARY = "primary", _("Primary")
    MIDDLE = "middle", _("Middle")
    SECONDARY = "secondary", _("Secondary")
    HIGHER_SECONDARY = "higher_secondary", _("Higher secondary")


class SchoolClass(BaseModel):
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="classes",
        verbose_name=_("organisation"),
    )
    campus = models.ForeignKey(
        Campus, on_delete=models.PROTECT, related_name="classes", verbose_name=_("campus")
    )
    name = models.CharField(_("name"), max_length=40)
    stage = models.CharField(_("stage"), max_length=24, choices=Stage.choices)
    position = models.PositiveSmallIntegerField(_("position"))

    unscoped = models.Manager["SchoolClass"]()
    objects = TenantManager["SchoolClass"](tenant_field="organisation_id")

    class Meta:
        default_manager_name = "unscoped"
        verbose_name = _("class")
        verbose_name_plural = _("classes")
        ordering = ("position", "name")
        constraints = (
            models.UniqueConstraint(
                fields=("campus", "name"),
                name="academics_class_unique_name_per_campus",
                violation_error_message=_("This campus already has a class with this name."),
            ),
            models.CheckConstraint(
                condition=~models.Q(name=""), name="academics_class_name_not_blank"
            ),
            models.CheckConstraint(
                condition=models.Q(stage__in=Stage.values), name="academics_class_stage_valid"
            ),
        )

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        if self.campus_id and self.campus.organisation_id != self.organisation_id:
            raise ValidationError(
                {"campus": _("The campus must belong to the class's organisation.")},
                code="campus_outside_organisation",
            )


class Section(BaseModel):
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="sections",
        verbose_name=_("organisation"),
    )
    school_class = models.ForeignKey(
        SchoolClass, on_delete=models.CASCADE, related_name="sections", verbose_name=_("class")
    )
    name = models.CharField(_("name"), max_length=24)
    capacity = models.PositiveSmallIntegerField(_("capacity"), null=True, blank=True)

    unscoped = models.Manager["Section"]()
    objects = TenantManager["Section"](tenant_field="organisation_id")

    class Meta:
        default_manager_name = "unscoped"
        verbose_name = _("section")
        verbose_name_plural = _("sections")
        ordering = ("name",)
        constraints = (
            models.UniqueConstraint(
                fields=("school_class", "name"),
                name="academics_section_unique_name_per_class",
                violation_error_message=_("This class already has a section with this name."),
            ),
            models.CheckConstraint(
                condition=~models.Q(name=""), name="academics_section_name_not_blank"
            ),
            models.CheckConstraint(
                condition=models.Q(capacity__isnull=True) | models.Q(capacity__gt=0),
                name="academics_section_capacity_positive",
            ),
        )

    def __str__(self) -> str:
        return f"{self.school_class.name} {self.name}"

    def clean(self) -> None:
        if self.school_class_id and self.school_class.organisation_id != self.organisation_id:
            raise ValidationError(
                {"school_class": _("The class must belong to the section's organisation.")},
                code="class_outside_organisation",
            )


class Subject(BaseModel):
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="subjects",
        verbose_name=_("organisation"),
    )
    name = models.CharField(_("name"), max_length=60)
    code = models.CharField(_("code"), max_length=12)

    unscoped = models.Manager["Subject"]()
    objects = TenantManager["Subject"](tenant_field="organisation_id")

    class Meta:
        default_manager_name = "unscoped"
        verbose_name = _("subject")
        verbose_name_plural = _("subjects")
        ordering = ("name",)
        constraints = (
            models.UniqueConstraint(
                fields=("organisation", "name"),
                name="academics_subject_unique_name",
                violation_error_message=_("A subject with this name already exists."),
            ),
            models.UniqueConstraint(
                fields=("organisation", "code"),
                name="academics_subject_unique_code",
                violation_error_message=_("A subject with this code already exists."),
            ),
            models.CheckConstraint(
                condition=~models.Q(name="") & ~models.Q(code=""),
                name="academics_subject_name_and_code_not_blank",
            ),
        )

    def __str__(self) -> str:
        return self.name


class ClassSubject(BaseModel):
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="class_subjects",
        verbose_name=_("organisation"),
    )
    school_class = models.ForeignKey(
        SchoolClass,
        on_delete=models.CASCADE,
        related_name="class_subjects",
        verbose_name=_("class"),
    )
    subject = models.ForeignKey(
        Subject, on_delete=models.PROTECT, related_name="class_subjects", verbose_name=_("subject")
    )

    unscoped = models.Manager["ClassSubject"]()
    objects = TenantManager["ClassSubject"](tenant_field="organisation_id")

    class Meta:
        default_manager_name = "unscoped"
        verbose_name = _("class subject")
        verbose_name_plural = _("class subjects")
        constraints = (
            models.UniqueConstraint(
                fields=("school_class", "subject"), name="academics_class_subject_unique"
            ),
        )

    def __str__(self) -> str:
        return f"{self.school_class} · {self.subject}"
