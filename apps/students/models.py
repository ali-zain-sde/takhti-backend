from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django_stubs_ext import StrOrPromise

from apps.academics.models import Section
from apps.accounts.models import User
from apps.core.fields import IdentityNumberField, PakistaniMobileField
from apps.core.identity import IDENTITY_NUMBER_PATTERN
from apps.core.models import BaseModel
from apps.core.phone import PAKISTANI_MOBILE_PATTERN
from apps.tenancy.managers import TenantManager
from apps.tenancy.models import Campus, Organisation


class Gender(models.TextChoices):
    MALE = "male", _("Male")
    FEMALE = "female", _("Female")


class StudentStatus(models.TextChoices):
    ENROLLED = "enrolled", _("Enrolled")
    WITHDRAWN = "withdrawn", _("Withdrawn")


class GuardianRelation(models.TextChoices):
    MOTHER = "mother", _("Mother")
    GUARDIAN = "guardian", _("Guardian")
    GRANDPARENT = "grandparent", _("Grandparent")
    SIBLING = "sibling", _("Sibling")
    OTHER = "other", _("Other")


def _identity_number_or_blank(field: str) -> models.Q:
    return models.Q(**{field: ""}) | models.Q(**{f"{field}__regex": IDENTITY_NUMBER_PATTERN})


class Family(BaseModel):
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="families",
        verbose_name=_("organisation"),
    )
    father_phone = PakistaniMobileField(_("father phone"))
    father_name = models.CharField(_("father name"), max_length=150)
    father_cnic = IdentityNumberField(_("father CNIC"))
    father_occupation = models.CharField(_("father occupation"), max_length=100, blank=True)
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
            models.CheckConstraint(
                condition=_identity_number_or_blank("father_cnic"),
                name="students_family_cnic_format",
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
    form_b_number = IdentityNumberField(_("Form-B number"))
    religion = models.CharField(_("religion"), max_length=40, blank=True)
    previous_school = models.CharField(_("previous school"), max_length=150, blank=True)
    status = models.CharField(
        _("status"), max_length=12, choices=StudentStatus.choices, default=StudentStatus.ENROLLED
    )
    withdrawn_on = models.DateField(_("withdrawn on"), null=True, blank=True)
    withdrawal_reason = models.CharField(_("withdrawal reason"), max_length=255, blank=True)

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
            models.CheckConstraint(
                condition=_identity_number_or_blank("form_b_number"),
                name="students_student_form_b_format",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=StudentStatus.values),
                name="students_student_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status=StudentStatus.WITHDRAWN, withdrawn_on__isnull=False)
                    | models.Q(status=StudentStatus.ENROLLED, withdrawn_on__isnull=True)
                ),
                name="students_student_withdrawal_date_matches_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(withdrawn_on__isnull=True)
                    | models.Q(admission_date__isnull=True)
                    | models.Q(withdrawn_on__gte=models.F("admission_date"))
                ),
                name="students_student_withdrawn_after_admission",
            ),
        )
        indexes = (
            models.Index(fields=("organisation", "section"), name="students_section_idx"),
            models.Index(fields=("organisation", "status"), name="students_status_idx"),
        )

    def __str__(self) -> str:
        return self.full_name

    def clean(self) -> None:
        super().clean()
        errors: dict[str, StrOrPromise] = {}
        if self.section_id and self.section.organisation_id != self.organisation_id:
            errors["section"] = _("This class belongs to another school.")
        elif self.section_id and self.campus_id != self.section.school_class.campus_id:
            errors["section"] = _("This class is on another campus.")
        today = timezone.localdate()
        for field in ("date_of_birth", "admission_date", "withdrawn_on"):
            value = getattr(self, field)
            if value is not None and value > today:
                errors[field] = _("This date is in the future.")
        if errors:
            raise ValidationError(errors)


class Guardian(BaseModel):
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="guardians",
        verbose_name=_("organisation"),
    )
    family = models.ForeignKey(
        Family, on_delete=models.CASCADE, related_name="guardians", verbose_name=_("family")
    )
    relation = models.CharField(_("relation"), max_length=16, choices=GuardianRelation.choices)
    full_name = models.CharField(_("full name"), max_length=150)
    phone = PakistaniMobileField(_("phone"))
    cnic = IdentityNumberField(_("CNIC"))
    receives_messages = models.BooleanField(_("receives messages"), default=True)

    unscoped = models.Manager["Guardian"]()
    objects = TenantManager["Guardian"](tenant_field="organisation_id")

    class Meta:
        default_manager_name = "unscoped"
        verbose_name = _("guardian")
        verbose_name_plural = _("guardians")
        ordering = ("created_at",)
        constraints = (
            models.UniqueConstraint(
                fields=("family", "phone"),
                name="students_guardian_unique_phone",
                violation_error_message=_("This family already has a contact with this phone."),
            ),
            models.UniqueConstraint(
                fields=("family",),
                condition=models.Q(relation=GuardianRelation.MOTHER),
                name="students_guardian_one_mother",
                violation_error_message=_("This family already has a mother on record."),
            ),
            models.CheckConstraint(
                condition=models.Q(relation__in=GuardianRelation.values),
                name="students_guardian_relation_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(full_name=""), name="students_guardian_name_not_blank"
            ),
            models.CheckConstraint(
                condition=models.Q(phone__regex=PAKISTANI_MOBILE_PATTERN),
                name="students_guardian_phone_format",
            ),
            models.CheckConstraint(
                condition=_identity_number_or_blank("cnic"), name="students_guardian_cnic_format"
            ),
        )

    def __str__(self) -> str:
        return f"{self.full_name} ({self.get_relation_display()})"

    def clean(self) -> None:
        super().clean()
        if self.family_id and self.family.organisation_id != self.organisation_id:
            raise ValidationError(
                {"family": _("This family belongs to another school.")}, code="family_mismatch"
            )


class AdmissionNumberChange(BaseModel):
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.PROTECT,
        related_name="admission_number_changes",
        verbose_name=_("organisation"),
    )
    student = models.ForeignKey(
        Student,
        on_delete=models.PROTECT,
        related_name="admission_number_changes",
        verbose_name=_("student"),
    )
    previous_number = models.CharField(_("previous number"), max_length=20, blank=True)
    new_number = models.CharField(_("new number"), max_length=20)
    reason = models.CharField(_("reason"), max_length=255, blank=True)
    changed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("changed by"),
    )

    unscoped = models.Manager["AdmissionNumberChange"]()
    objects = TenantManager["AdmissionNumberChange"](tenant_field="organisation_id")

    class Meta:
        default_manager_name = "unscoped"
        verbose_name = _("admission number change")
        verbose_name_plural = _("admission number changes")
        ordering = ("-created_at",)
        constraints = (
            models.CheckConstraint(
                condition=~models.Q(new_number=""),
                name="students_admission_change_new_not_blank",
            ),
            models.CheckConstraint(
                condition=~models.Q(previous_number=models.F("new_number")),
                name="students_admission_change_differs",
            ),
        )
        indexes = (
            models.Index(fields=("student", "-created_at"), name="students_admission_change_idx"),
        )

    def __str__(self) -> str:
        return f"{self.previous_number or '—'} → {self.new_number}"
