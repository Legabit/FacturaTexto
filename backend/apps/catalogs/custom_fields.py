"""Safe metadata-driven CustomFieldEngine (allowlisted DB paths, RE2, HTML escaping)."""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

import re2
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import EmailValidator
from django.utils.html import escape as html_escape

from apps.catalogs.models import (
    Customer,
    FieldSourceType,
    FieldTargetMapping,
    InvoiceFieldDefinition,
    ItemTemplate,
    OrganizationCatalog,
    OrganizationCatalogEntry,
)
from apps.organizations.models import Organization

MAX_OPEN_FIELD_LENGTH = 500
MAX_REGEX_LENGTH = 200

ALLOWLISTED_DB_ENTITY_PATHS: frozenset[str] = frozenset(
    {
        "customer.internal_code",
        "customer.default_payment_form",
        "customer.default_cfdi_use",
        "customer.credit_days",
        "customer.email",
        "item_template.sku",
        "organization.postal_code",
    }
)

_EXTRA_ATTR_PATH_RE = re.compile(r"^customer\.extra_attributes\.([a-zA-Z0-9_-]{1,64})$")
_NESTED_QUANTIFIER_RE = re.compile(r"\([^)]*[+*][^)]*\)\s*(?:[+*?]|\{\d+,?\d*\})")
_EMAIL_VALIDATOR = EmailValidator()

_HTML_ESCAPED_TARGETS: frozenset[str] = frozenset(
    {
        FieldTargetMapping.PDF_CUSTOM_SECTION.value,
        FieldTargetMapping.EMAIL_METADATA.value,
    }
)


class OpenFieldDataType(StrEnum):
    TEXT = "TEXT"
    NUMBER = "NUMBER"
    DATE = "DATE"
    EMAIL = "EMAIL"


class ValidatorPreset(StrEnum):
    NONE = "NONE"
    ALPHANUMERIC = "ALPHANUMERIC"
    PO_NUMBER = "PO_NUMBER"
    VEHICLE_PLATE = "VEHICLE_PLATE"
    UUID = "UUID"


_PRESET_PATTERNS: dict[ValidatorPreset, str] = {
    ValidatorPreset.ALPHANUMERIC: r"^[A-Za-z0-9 _.-]+$",
    ValidatorPreset.PO_NUMBER: r"^[A-Za-z0-9/_-]{2,40}$",
    ValidatorPreset.VEHICLE_PLATE: r"^[A-Z0-9-]{5,12}$",
    ValidatorPreset.UUID: (
        r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
    ),
}


class CustomFieldValidationError(ValueError):
    """Raised when a field definition or user input fails security/validation rules."""


@dataclass(frozen=True)
class ResolvedCustomField:
    key: str
    label: str
    target_mapping: str
    raw_value: str
    formatted_value: str


def strip_control_chars(value: str) -> str:
    """Remove ASCII control characters while normalizing whitespace separators."""
    chars: list[str] = []
    for ch in value:
        code = ord(ch)
        if ch in ("\t", "\n", "\r"):
            chars.append(" ")
        elif code < 32 or code == 127:
            continue
        else:
            chars.append(ch)
    return "".join(chars).strip()


def format_target_value(value: str, target_mapping: str) -> str:
    """Sanitize control chars and HTML-escape values targeting PDF or email templates."""
    cleaned = strip_control_chars(value)
    if target_mapping in _HTML_ESCAPED_TARGETS:
        return html_escape(cleaned)
    return cleaned


def validate_db_entity_path(path: Any) -> str:
    """Validate that a DB_ENTITY_FIELD path is strictly on the server-side allowlist."""
    if not isinstance(path, str) or not path.strip():
        raise CustomFieldValidationError("field_path must be a non-empty string.")
    candidate = path.strip()
    if "__" in candidate:
        raise CustomFieldValidationError("ORM relation traversal ('__') is prohibited.")
    if candidate in ALLOWLISTED_DB_ENTITY_PATHS:
        return candidate
    if _EXTRA_ATTR_PATH_RE.match(candidate):
        return candidate
    raise CustomFieldValidationError(f"Disallowed DB_ENTITY_FIELD path: {candidate!r}")


def compile_safe_regex(pattern: Any) -> re2.Regexp:
    """Compile custom regex using linear-time google-re2 after rejecting ReDoS patterns."""
    if not isinstance(pattern, str) or not pattern:
        raise CustomFieldValidationError("custom_regex must be a non-empty string.")
    if len(pattern) > MAX_REGEX_LENGTH:
        raise CustomFieldValidationError(
            f"custom_regex cannot exceed {MAX_REGEX_LENGTH} characters."
        )
    if _NESTED_QUANTIFIER_RE.search(pattern):
        raise CustomFieldValidationError(
            "custom_regex contains nested quantifiers and was rejected to prevent ReDoS."
        )
    options = re2.Options()
    options.log_errors = False
    try:
        return re2.compile(pattern, options=options)
    except re2.error as exc:
        raise CustomFieldValidationError(f"Invalid or unsupported RE2 regex: {exc}") from exc


def _validate_db_entity_config(config: dict[str, Any]) -> dict[str, Any]:
    allowed_keys = {"field_path", "allow_user_override"}
    unknown = set(config.keys()) - allowed_keys
    if unknown:
        raise CustomFieldValidationError(f"Unknown source_config keys: {sorted(unknown)}")
    field_path = validate_db_entity_path(config.get("field_path"))
    allow_override = config.get("allow_user_override", True)
    if not isinstance(allow_override, bool):
        raise CustomFieldValidationError("allow_user_override must be a boolean.")
    return {"field_path": field_path, "allow_user_override": allow_override}


def _validate_db_catalog_config(
    config: dict[str, Any], *, organization_id: uuid.UUID
) -> dict[str, Any]:
    allowed_keys = {"catalog_id"}
    unknown = set(config.keys()) - allowed_keys
    if unknown:
        raise CustomFieldValidationError(f"Unknown source_config keys: {sorted(unknown)}")
    raw_catalog_id = config.get("catalog_id")
    try:
        catalog_uuid = uuid.UUID(str(raw_catalog_id))
    except (ValueError, TypeError) as exc:
        raise CustomFieldValidationError("catalog_id must be a valid UUID.") from exc

    exists = OrganizationCatalog.objects.filter(
        id=catalog_uuid,
        organization_id=organization_id,
    ).exists()
    if not exists:
        raise CustomFieldValidationError(
            "Selected catalog does not exist in the active organization."
        )
    return {"catalog_id": str(catalog_uuid)}


def _validate_open_field_config(config: dict[str, Any]) -> dict[str, Any]:
    allowed_keys = {
        "data_type",
        "min_length",
        "max_length",
        "min_value",
        "max_value",
        "validator_preset",
        "custom_regex",
    }
    unknown = set(config.keys()) - allowed_keys
    if unknown:
        raise CustomFieldValidationError(f"Unknown source_config keys: {sorted(unknown)}")

    raw_type = config.get("data_type", OpenFieldDataType.TEXT.value)
    try:
        data_type = OpenFieldDataType(str(raw_type))
    except ValueError as exc:
        raise CustomFieldValidationError(f"Unsupported data_type: {raw_type!r}") from exc

    min_length = config.get("min_length", 0)
    max_length = config.get("max_length", 255)
    if isinstance(min_length, bool) or not isinstance(min_length, int) or min_length < 0:
        raise CustomFieldValidationError("min_length must be a non-negative integer.")
    if (
        isinstance(max_length, bool)
        or not isinstance(max_length, int)
        or max_length < 1
        or max_length > MAX_OPEN_FIELD_LENGTH
    ):
        raise CustomFieldValidationError(
            f"max_length must be between 1 and {MAX_OPEN_FIELD_LENGTH}."
        )
    if min_length > max_length:
        raise CustomFieldValidationError("min_length cannot exceed max_length.")

    preset_raw = config.get("validator_preset", ValidatorPreset.NONE.value)
    try:
        preset = ValidatorPreset(str(preset_raw))
    except ValueError as exc:
        raise CustomFieldValidationError(f"Unsupported validator_preset: {preset_raw!r}") from exc

    validated: dict[str, Any] = {
        "data_type": data_type.value,
        "min_length": min_length,
        "max_length": max_length,
        "validator_preset": preset.value,
    }

    custom_regex = config.get("custom_regex")
    if custom_regex is not None and custom_regex != "":
        compile_safe_regex(custom_regex)
        validated["custom_regex"] = custom_regex

    min_val = config.get("min_value")
    max_val = config.get("max_value")
    if min_val is not None:
        validated["min_value"] = _parse_bound(min_val, "min_value")
    if max_val is not None:
        validated["max_value"] = _parse_bound(max_val, "max_value")
    if (
        min_val is not None
        and max_val is not None
        and Decimal(validated["min_value"]) > Decimal(validated["max_value"])
    ):
        raise CustomFieldValidationError("min_value cannot exceed max_value.")

    return validated


def _parse_bound(raw: Any, name: str) -> str:
    if isinstance(raw, bool):
        raise CustomFieldValidationError(f"{name} cannot be a boolean.")
    try:
        dec = Decimal(str(raw))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise CustomFieldValidationError(f"{name} must be numeric.") from exc
    if not dec.is_finite():
        raise CustomFieldValidationError(f"{name} must be finite.")
    return str(dec)


def _validate_fixed_default_config(config: dict[str, Any]) -> dict[str, Any]:
    allowed_keys = {"default_value"}
    unknown = set(config.keys()) - allowed_keys
    if unknown:
        raise CustomFieldValidationError(f"Unknown source_config keys: {sorted(unknown)}")
    val = config.get("default_value")
    if not isinstance(val, (str, int, float, bool)):
        raise CustomFieldValidationError("default_value must be a scalar value.")
    cleaned = strip_control_chars(str(val))
    if not cleaned or len(cleaned) > MAX_OPEN_FIELD_LENGTH:
        raise CustomFieldValidationError(
            f"default_value must be 1 to {MAX_OPEN_FIELD_LENGTH} characters."
        )
    return {"default_value": cleaned}


def _lookup_entity_value(
    *,
    field_path: str,
    organization: Organization,
    customer: Customer | None,
    item_template: ItemTemplate | None,
) -> str:
    if field_path == "organization.postal_code":
        return str(organization.postal_code or "")
    if field_path == "item_template.sku":
        return str(item_template.sku if item_template is not None else "")
    if customer is None:
        return ""
    if field_path == "customer.internal_code":
        return str(customer.internal_code or "")
    if field_path == "customer.default_payment_form":
        return str(customer.default_payment_form or "")
    if field_path == "customer.default_cfdi_use":
        return str(customer.default_cfdi_use or "")
    if field_path == "customer.credit_days":
        return str(customer.credit_days)
    if field_path == "customer.email":
        return str(customer.email or "")

    attr_key = field_path.removeprefix("customer.extra_attributes.")
    raw_val = (customer.extra_attributes or {}).get(attr_key, "")
    return "" if raw_val is None else str(raw_val)


def _validate_open_value(raw_value: str, config: dict[str, Any]) -> str:
    cleaned = strip_control_chars(raw_value)
    max_length = int(config.get("max_length", 255))
    min_length = int(config.get("min_length", 0))

    if len(cleaned) > max_length:
        raise CustomFieldValidationError(f"Value exceeds max length of {max_length}.")
    if len(cleaned) < min_length:
        raise CustomFieldValidationError(f"Value must be at least {min_length} characters.")

    data_type = OpenFieldDataType(str(config.get("data_type", OpenFieldDataType.TEXT.value)))
    if data_type == OpenFieldDataType.NUMBER:
        try:
            num = Decimal(cleaned)
        except (InvalidOperation, ValueError) as exc:
            raise CustomFieldValidationError("Value must be a valid number.") from exc
        if not num.is_finite():
            raise CustomFieldValidationError("Value must be a finite number.")
        if "min_value" in config and num < Decimal(str(config["min_value"])):
            raise CustomFieldValidationError(f"Value must be >= {config['min_value']}.")
        if "max_value" in config and num > Decimal(str(config["max_value"])):
            raise CustomFieldValidationError(f"Value must be <= {config['max_value']}.")
    elif data_type == OpenFieldDataType.DATE:
        try:
            date.fromisoformat(cleaned)
        except ValueError as exc:
            raise CustomFieldValidationError(
                "Value must be a valid ISO date (YYYY-MM-DD)."
            ) from exc
    elif data_type == OpenFieldDataType.EMAIL:
        try:
            _EMAIL_VALIDATOR(cleaned)
        except DjangoValidationError as exc:
            raise CustomFieldValidationError("Value must be a valid email address.") from exc

    preset = ValidatorPreset(str(config.get("validator_preset", ValidatorPreset.NONE.value)))
    if preset != ValidatorPreset.NONE:
        preset_re = re2.compile(_PRESET_PATTERNS[preset])
        if preset_re.fullmatch(cleaned) is None:
            raise CustomFieldValidationError(f"Value does not match preset {preset.value}.")

    custom_regex = config.get("custom_regex")
    if custom_regex:
        compiled = compile_safe_regex(custom_regex)
        if compiled.fullmatch(cleaned) is None:
            raise CustomFieldValidationError("Value does not match configured pattern.")

    return cleaned


class CustomFieldEngine:
    """Stateless validation and resolution engine for InvoiceFieldDefinition rules."""

    @staticmethod
    def validate_definition_config(
        *,
        source_type: str,
        source_config: Any,
        organization_id: uuid.UUID,
    ) -> dict[str, Any]:
        if not isinstance(source_config, dict):
            raise CustomFieldValidationError("source_config must be a JSON object.")

        if source_type == FieldSourceType.DB_ENTITY_FIELD.value:
            return _validate_db_entity_config(source_config)
        if source_type == FieldSourceType.DB_CATALOG_SELECT.value:
            return _validate_db_catalog_config(source_config, organization_id=organization_id)
        if source_type == FieldSourceType.OPEN_FIELD.value:
            return _validate_open_field_config(source_config)
        if source_type == FieldSourceType.FIXED_DEFAULT.value:
            return _validate_fixed_default_config(source_config)
        raise CustomFieldValidationError(f"Unsupported source_type: {source_type!r}")

    @staticmethod
    def resolve_fields(
        *,
        definitions: Sequence[InvoiceFieldDefinition],
        raw_inputs: dict[str, Any],
        organization: Organization,
        customer: Customer | None = None,
        item_template: ItemTemplate | None = None,
    ) -> dict[str, ResolvedCustomField]:
        if not isinstance(raw_inputs, dict):
            raise CustomFieldValidationError("inputs must be a JSON object.")

        resolved: dict[str, ResolvedCustomField] = {}
        ordered_defs = sorted(
            (d for d in definitions if d.is_active),
            key=lambda d: (d.display_order, d.key),
        )

        for field_def in ordered_defs:
            cfg = field_def.source_config or {}
            provided = raw_inputs.get(field_def.key)
            raw_val = ""

            if field_def.source_type == FieldSourceType.FIXED_DEFAULT.value:
                raw_val = str(cfg.get("default_value", ""))
            elif field_def.source_type == FieldSourceType.DB_ENTITY_FIELD.value:
                path = validate_db_entity_path(cfg.get("field_path"))
                allow_override = bool(cfg.get("allow_user_override", True))
                if allow_override and provided is not None and str(provided).strip() != "":
                    raw_val = strip_control_chars(str(provided))
                else:
                    raw_val = _lookup_entity_value(
                        field_path=path,
                        organization=organization,
                        customer=customer,
                        item_template=item_template,
                    )
            elif field_def.source_type == FieldSourceType.DB_CATALOG_SELECT.value:
                catalog_id = uuid.UUID(str(cfg.get("catalog_id")))
                catalog_exists = OrganizationCatalog.objects.filter(
                    id=catalog_id,
                    organization_id=organization.id,
                    is_active=True,
                ).exists()
                if not catalog_exists:
                    raise CustomFieldValidationError(
                        f"Catalog for field {field_def.key!r} is missing or inactive."
                    )
                if provided is not None and str(provided).strip() != "":
                    code = strip_control_chars(str(provided))
                    entry = OrganizationCatalogEntry.objects.filter(
                        organization_id=organization.id,
                        catalog_id=catalog_id,
                        code=code,
                        is_active=True,
                    ).first()
                    if entry is None:
                        raise CustomFieldValidationError(
                            f"Invalid catalog selection {code!r} for field {field_def.key!r}."
                        )
                    raw_val = entry.code
            elif field_def.source_type == FieldSourceType.OPEN_FIELD.value:
                if provided is not None and str(provided).strip() != "":
                    if len(str(provided)) > MAX_OPEN_FIELD_LENGTH * 2:
                        raise CustomFieldValidationError(
                            f"Input for {field_def.key!r} exceeds maximum allowed length."
                        )
                    raw_val = _validate_open_value(str(provided), cfg)
            else:
                raise CustomFieldValidationError(
                    f"Unsupported source_type: {field_def.source_type!r}"
                )

            cleaned_val = strip_control_chars(raw_val)
            if not cleaned_val:
                if field_def.is_required:
                    raise CustomFieldValidationError(
                        f"Required custom field {field_def.key!r} is missing."
                    )
                continue

            if len(cleaned_val) > MAX_OPEN_FIELD_LENGTH:
                raise CustomFieldValidationError(
                    f"Resolved value for {field_def.key!r} exceeds {MAX_OPEN_FIELD_LENGTH} chars."
                )

            formatted = format_target_value(cleaned_val, field_def.target_mapping)
            resolved[field_def.key] = ResolvedCustomField(
                key=field_def.key,
                label=field_def.label,
                target_mapping=field_def.target_mapping,
                raw_value=cleaned_val,
                formatted_value=formatted,
            )

        return resolved
