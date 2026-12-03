"""Unit and Hypothesis property-based tests for canonical Mexican phone normalization."""

from __future__ import annotations

import re

import pytest
from django.core.exceptions import ValidationError
from hypothesis import given, settings
from hypothesis import strategies as st

from apps.core.phone import InvalidPhoneNumberError, normalize_mx_phone, validate_mx_phone

_CANONICAL_RE = re.compile(r"^\+52[0-9]{10}$")
_TEN_DIGITS = st.text(alphabet="0123456789", min_size=10, max_size=10)
_SEPS = st.sampled_from(["", " ", "-", ".", "(", ")"])


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("5512345678", "+525512345678"),
        ("55 1234-5678", "+525512345678"),
        ("(81) 1234.5678", "+528112345678"),
        ("525512345678", "+525512345678"),
        ("+525512345678", "+525512345678"),
        ("0052 55 1234 5678", "+525512345678"),
        ("5215512345678", "+525512345678"),
        ("+5215512345678", "+525512345678"),
        ("00521 55 1234 5678", "+525512345678"),
        ("  +52 (1) 33-1234-5678  ", "+523312345678"),
    ],
)
def test_normalize_mx_phone_valid_formats(raw: str, expected: str) -> None:
    assert normalize_mx_phone(raw) == expected
    validate_mx_phone(raw)


@pytest.mark.parametrize(
    "bad_input",
    [
        "",
        "   ",
        "+",
        "+00525512345678",
        "123456789",
        "12345678901",
        "+15551234567",
        "+34612345678",
        "5225512345678",
        "551234567a",
        "٥٥١٢٣٤٥٦٧٨",  # Arabic-Indic non-ASCII digits
        "5512345678\n",
        "5512345678\x00",
        "5512345678' OR 1=1 --",
        "<script>alert(1)</script>",
        "5" * 65,
    ],
)
def test_normalize_mx_phone_rejects_invalid_inputs(bad_input: str) -> None:
    with pytest.raises(InvalidPhoneNumberError):
        normalize_mx_phone(bad_input)
    with pytest.raises(ValidationError):
        validate_mx_phone(bad_input)


def test_normalize_mx_phone_rejects_non_string() -> None:
    with pytest.raises(InvalidPhoneNumberError):
        normalize_mx_phone(5512345678)  # type: ignore[arg-type]


@given(
    national=_TEN_DIGITS,
    prefix=st.sampled_from(["", "52", "+52", "0052", "521", "+521", "00521"]),
    sep1=_SEPS,
    sep2=_SEPS,
)
@settings(max_examples=1000)
def test_hypothesis_valid_mx_phone_normalizes_and_is_idempotent(
    national: str,
    prefix: str,
    sep1: str,
    sep2: str,
) -> None:
    raw = f"{prefix}{sep1}{national[:2]}{sep2}{national[2:6]}{sep1}{national[6:]}"
    normalized = normalize_mx_phone(raw)
    assert _CANONICAL_RE.match(normalized)
    assert normalized == f"+52{national}"
    assert normalize_mx_phone(normalized) == normalized


@given(arbitrary=st.text(min_size=0, max_size=128))
@settings(max_examples=1000)
def test_hypothesis_arbitrary_unicode_never_crashes_or_bypasses_format(arbitrary: str) -> None:
    try:
        result = normalize_mx_phone(arbitrary)
    except InvalidPhoneNumberError:
        return
    assert _CANONICAL_RE.match(result)
