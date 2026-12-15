import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

IDENTITY_NUMBER_PATTERN = r"^[0-9]{5}-[0-9]{7}-[0-9]$"

_IDENTITY_DIGITS = 13
_NON_DIGITS = re.compile(r"\D")


def normalize_identity_number(value: str) -> str:
    digits = _NON_DIGITS.sub("", value)
    if len(digits) != _IDENTITY_DIGITS:
        raise ValidationError(
            _("Enter the 13-digit number, for example 35202-1234567-1."), code="invalid_identity"
        )
    return f"{digits[:5]}-{digits[5:12]}-{digits[12]}"


def mask_identity_number(value: str) -> str:
    if not value:
        return value
    return f"*****-*******-{value[-1]}"
