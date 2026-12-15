import pytest
from django.core.exceptions import ValidationError

from apps.core.fields import IdentityNumberField
from apps.core.identity import mask_identity_number, normalize_identity_number


@pytest.mark.parametrize(
    "raw", ["35202-1234567-1", "3520212345671", "35202 1234567 1", " 35202-1234567-1 "]
)
def test_normalizes_identity_numbers_to_dashed_form(raw: str) -> None:
    assert normalize_identity_number(raw) == "35202-1234567-1"


@pytest.mark.parametrize("raw", ["", "35202-1234567", "35202-1234567-12", "abc"])
def test_rejects_numbers_without_thirteen_digits(raw: str) -> None:
    with pytest.raises(ValidationError) as caught:
        normalize_identity_number(raw)

    assert caught.value.code == "invalid_identity"


def test_field_normalizes_and_keeps_blank() -> None:
    field = IdentityNumberField()

    assert field.to_python("3520212345671") == "35202-1234567-1"
    assert field.to_python("") == ""
    assert field.to_python(None) is None
    assert field.blank


def test_masks_all_but_the_check_digit() -> None:
    assert mask_identity_number("35202-1234567-1") == "*****-*******-1"
    assert mask_identity_number("") == ""
