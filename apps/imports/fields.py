from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _
from django_stubs_ext import StrOrPromise


@dataclass(frozen=True, slots=True)
class ImportField:
    key: str
    label: StrOrPromise
    required: bool
    aliases: tuple[str, ...]


STUDENT_FIELDS: tuple[ImportField, ...] = (
    ImportField(
        "student_name",
        _("Student name"),
        True,
        (
            "student name",
            "name",
            "name of student",
            "student",
            "full name",
            "نام",
            "طالب علم کا نام",
        ),
    ),
    ImportField(
        "father_name",
        _("Father name"),
        True,
        ("father name", "fathers name", "f name", "father", "parent name", "ولدیت", "والد کا نام"),
    ),
    ImportField(
        "father_phone",
        _("Father phone"),
        True,
        (
            "father phone",
            "father mobile",
            "father cell",
            "phone",
            "mobile",
            "mobile no",
            "contact",
            "contact no",
            "cell",
            "cell no",
            "whatsapp",
            "فون",
            "موبائل",
        ),
    ),
    ImportField(
        "class_name",
        _("Class"),
        True,
        ("class", "grade", "class name", "std", "standard", "جماعت", "کلاس"),
    ),
    ImportField("section_name", _("Section"), False, ("section", "sec", "سیکشن")),
    ImportField(
        "admission_number",
        _("Admission number"),
        False,
        (
            "admission number",
            "admission no",
            "adm no",
            "gr no",
            "gr number",
            "reg no",
            "registration no",
            "roll no",
            "داخلہ نمبر",
        ),
    ),
    ImportField(
        "date_of_birth",
        _("Date of birth"),
        False,
        ("date of birth", "dob", "birth date", "تاریخ پیدائش"),
    ),
    ImportField("gender", _("Gender"), False, ("gender", "sex", "جنس")),
    ImportField(
        "admission_date",
        _("Admission date"),
        False,
        ("admission date", "date of admission", "doa", "تاریخ داخلہ"),
    ),
    ImportField(
        "form_b_number",
        _("Form-B number"),
        False,
        ("form b", "b form", "form b number", "b form no", "birth certificate", "ب فارم"),
    ),
    ImportField(
        "father_cnic",
        _("Father CNIC"),
        False,
        ("father cnic", "cnic", "father nic", "nic", "شناختی کارڈ"),
    ),
    ImportField("address", _("Address"), False, ("address", "home address", "پتہ")),
)
