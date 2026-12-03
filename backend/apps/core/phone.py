"""Canonical Mexican E.164 phone number normalizer and validator."""

from django.core.exceptions import ValidationError

_MAX_INPUT_LENGTH = 64
_SEPARATORS = frozenset({" ", "-", ".", "(", ")"})


class InvalidPhoneNumberError(ValueError):
    """Raised when a phone number cannot be normalized to Mexican E.164 (+52XXXXXXXXXX)."""


def normalize_mx_phone(raw: str) -> str:
    """Normalize Mexican phone formats (10-digit, 52, 521) to canonical E.164 (+52XXXXXXXXXX).

    Strictly accepts ASCII digits, optional leading '+' or '00', and common formatting
    separators (' ', '-', '.', '(', ')'). Rejects non-ASCII digits, letters, control chars,
    oversized strings, and non-Mexican numbers.
    """
    if not isinstance(raw, str):
        raise InvalidPhoneNumberError("Phone number must be a string.")

    if len(raw) > _MAX_INPUT_LENGTH:
        raise InvalidPhoneNumberError("Phone number exceeds maximum allowed length.")

    for ch in raw:
        if ord(ch) < 32 or ord(ch) == 127:
            raise InvalidPhoneNumberError("Phone number contains invalid control characters.")

    stripped = raw.strip(" ")
    if not stripped:
        raise InvalidPhoneNumberError("Phone number cannot be empty.")

    has_plus = stripped.startswith("+")
    body = stripped[1:] if has_plus else stripped

    if not body:
        raise InvalidPhoneNumberError("Phone number contains no digits.")

    digits_chars: list[str] = []
    for ch in body:
        if ch in _SEPARATORS:
            continue
        if "0" <= ch <= "9":
            digits_chars.append(ch)
            continue
        raise InvalidPhoneNumberError(f"Phone number contains unsupported character: {ch!r}")

    digits = "".join(digits_chars)

    if has_plus and digits.startswith("00"):
        raise InvalidPhoneNumberError("Invalid '+00' prefix.")

    if not has_plus and digits.startswith("0052") and len(digits) in (14, 15):
        digits = digits[2:]

    if len(digits) == 10:
        national = digits
    elif len(digits) == 12 and digits.startswith("52"):
        national = digits[2:]
    elif len(digits) == 13 and digits.startswith("521"):
        national = digits[3:]
    else:
        raise InvalidPhoneNumberError(
            "Phone number must be a valid 10-digit Mexican number (with optional 52 or 521 prefix)."
        )

    return f"+52{national}"


def validate_mx_phone(value: str) -> None:
    """Django field validator enforcing canonical Mexican E.164 phone numbers."""
    try:
        normalize_mx_phone(value)
    except InvalidPhoneNumberError as exc:
        raise ValidationError(str(exc), code="invalid_mx_phone") from exc
