from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.academics.models import Section
from apps.core.fields import PakistaniMobileField
from apps.core.models import BaseModel
from apps.core.phone import PAKISTANI_MOBILE_PATTERN
from apps.tenancy.managers import TenantManager
from apps.tenancy.models import Campus, Organisation


class Gender(models.TextChoices):
    MALE = "male", _("Male")
    FEMALE = "female", _("Female")


class Family(BaseModel):
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="families",
        verbose_name=_("organisation"),
    )
    father_phone = PakistaniMobileField(_("father phone"))
    father_name = models.CharField(_("father name"), max_length=150)
    father_cnic = models.CharField(_("father CNIC"), max_length=15, blank=True)
    address = models.CharField(_("address"), max_length=255, blank=True)

    unscoped = models.Manager["Family"]()
    objects = TenantManager["Family"](tenant_field="organisation_id")

    class Meta:
        default_manager_name = "unscoped"
        verbose_name = _("family")
        verbose_name_plural = _("families")
        ordering = ("father_name",)
        constraints = (
            models.UniqueConstraint(
                fields=("organisation", "father_phone"),
                name="students_family_unique_phone",
                violation_error_message=_("A family with this phone number already exists."),
            ),
            models.CheckConstraint(
                condition=models.Q(father_phone__regex=PAKISTANI_MOBILE_PATTERN),
                name="students_family_phone_format",
            ),
            models.CheckConstraint(
                condition=~models.Q(father_name=""), name="students_family_father_name_not_blank"
            ),
        )

    def __str__(self) -> str:
        return f"{self.father_name} ({self.father_phone})"


class Student(BaseModel):
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="students",
        verbose_name=_("organisation"),
    )
    campus = models.ForeignKey(
        Campus, on_delete=models.PROTECT, related_name="students", verbose_name=_("campus")
    )
    family = models.ForeignKey(
        Family, on_delete=models.PROTECT, related_name="students", verbose_name=_("family")
    )
    section = models.ForeignKey(
        Section, on_delete=models.PROTECT, related_name="students", verbose_name=_("section")
    )
    full_name = models.CharField(_("full name"), max_length=150)
    admission_number = models.CharField(_("admission number"), max_length=20, blank=True)
    date_of_birth = models.DateField(_("date of birth"), null=True, blank=True)
    admission_date = models.DateField(_("admission date"), null=True, blank=True)
    gender = models.CharField(_("gender"), max_length=8, choices=Gender.choices, blank=True)
    form_b_number = models.CharField(_("Form-B number"), max_length=15, blank=True)

    unscoped = models.Manager["Student"]()
    objects = TenantManager["Student"](tenant_field="organisation_id")

    class Meta:
        default_manager_name = "unscoped"
        verbose_name = _("student")
        verbose_name_plural = _("students")
        ordering = ("full_name",)
        constraints = (
            models.UniqueConstraint(
                fields=("organisation", "admission_number"),
                condition=~models.Q(admission_number=""),
                name="students_student_unique_admission_number",
                violation_error_message=_("This admission number is already in use."),
            ),
            models.CheckConstraint(
                condition=~models.Q(full_name=""), name="students_student_name_not_blank"
            ),
            models.CheckConstraint(
                condition=models.Q(gender__in=["", *Gender.values]),
                name="students_student_gender_valid",
            ),
        )
        indexes = (models.Index(fields=("organisation", "section"), name="students_section_idx"),)

    def __str__(self) -> str:
        return self.full_name
