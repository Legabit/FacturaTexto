"""Catalogs and company-defined custom invoice field models (all RLS-enforced)."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from apps.catalogs.tax import TaxConfigurationError, validate_tax_config
from apps.core.validators import (
    normalize_rfc,
    validate_postal_code,
    validate_rfc,
    validate_sat_cfdi_use,
    validate_sat_payment_form,
    validate_sat_product_key,
    validate_sat_tax_regime,
    validate_sat_unit_key,
)
from apps.tenancy.models import TenantScopedModel

_FIELD_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_EXTRA_ATTR_KEY_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def validate_flat_attributes(value: Any) -> dict[str, str | int | float | bool]:
    """Ensure extra_attributes/metadata JSONB is a bounded flat scalar mapping."""
    if not isinstance(value, dict):
        raise ValidationError("Attributes must be a JSON object.")
    if len(value) > 32:
        raise ValidationError("At most 32 custom attribute keys are allowed.")
    cleaned: dict[str, str | int | float | bool] = {}
    for k, v in value.items():
        if not isinstance(k, str) or not _EXTRA_ATTR_KEY_RE.match(k):
            raise ValidationError(f"Invalid attribute key: {k!r}")
        if not isinstance(v, (str, int, float, bool)):
            raise ValidationError(f"Attribute {k!r} must have a scalar value.")
        if isinstance(v, str) and len(v) > 255:
            raise ValidationError(f"Attribute {k!r} exceeds 255 characters.")
        cleaned[k] = v
    return cleaned


class Customer(TenantScopedModel):
    """Tenant-scoped frequent CFDI 4.0 customer."""

    rfc = models.CharField(max_length=13, validators=[validate_rfc])
    legal_name = models.CharField(max_length=255)
    tax_regime = models.CharField(max_length=10, validators=[validate_sat_tax_regime])
    postal_code = models.CharField(max_length=5, validators=[validate_postal_code])
    email = models.EmailField()
    internal_code = models.CharField(max_length=64, blank=True, default="")
    default_payment_form = models.CharField(
        max_length=4,
        blank=True,
        default="",
        validators=[validate_sat_payment_form],
    )
    default_cfdi_use = models.CharField(
        max_length=8,
        blank=True,
        default="",
        validators=[validate_sat_cfdi_use],
    )
    credit_days = models.PositiveIntegerField(default=0)
    extra_attributes = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("legal_name", "id")
        constraints = (
            models.UniqueConstraint(
                fields=["organization", "rfc"],
                name="uniq_customer_org_rfc",
            ),
        )

    def __str__(self) -> str:
        return f"{self.legal_name} ({self.rfc})"

    def clean(self) -> None:
        super().clean()
        if self.rfc:
            self.rfc = normalize_rfc(self.rfc)
        if self.default_cfdi_use:
            self.default_cfdi_use = self.default_cfdi_use.strip().upper()
        self.extra_attributes = validate_flat_attributes(self.extra_attributes)

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.rfc:
            self.rfc = normalize_rfc(self.rfc)
        if self.default_cfdi_use:
            self.default_cfdi_use = self.default_cfdi_use.strip().upper()
        super().save(*args, **kwargs)


class ItemTemplate(TenantScopedModel):
    """Tenant-scoped editable product/service line-item template with SAT tax rules."""

    name = models.CharField(max_length=120)
    description = models.CharField(max_length=1000)
    sku = models.CharField(max_length=64, blank=True, default="")
    sat_product_key = models.CharField(max_length=8, validators=[validate_sat_product_key])
    sat_unit_key = models.CharField(max_length=3, validators=[validate_sat_unit_key])
    default_unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        validators=[MinValueValidator(Decimal("0.0001"))],
    )
    tax_config = models.JSONField(default=dict)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name", "id")

    def __str__(self) -> str:
        return f"{self.name} ({self.sat_product_key})"

    def clean(self) -> None:
        super().clean()
        if self.sat_unit_key:
            self.sat_unit_key = self.sat_unit_key.strip().upper()
        try:
            validate_tax_config(self.tax_config)
        except TaxConfigurationError as exc:
            raise ValidationError({"tax_config": str(exc)}) from exc


class OrganizationCatalog(TenantScopedModel):
    """Tenant-defined custom lookup catalog (e.g., Branches, Cost Centers, Projects)."""

    slug = models.SlugField(max_length=64)
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=500, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name", "id")
        constraints = (
            models.UniqueConstraint(
                fields=["organization", "slug"],
                name="uniq_org_catalog_slug",
            ),
            models.UniqueConstraint(
                fields=["id", "organization"],
                name="uniq_org_catalog_id_org",
            ),
        )

    def __str__(self) -> str:
        return f"{self.name} ({self.slug})"


class OrganizationCatalogEntry(TenantScopedModel):
    """Entry belonging to an OrganizationCatalog within the same organization."""

    catalog = models.ForeignKey(
        OrganizationCatalog,
        on_delete=models.CASCADE,
        related_name="entries",
    )
    code = models.CharField(max_length=64)
    label = models.CharField(max_length=255)
    metadata = models.JSONField(default=dict, blank=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("display_order", "label", "id")
        constraints = (
            models.UniqueConstraint(
                fields=["catalog", "code"],
                name="uniq_catalog_entry_code",
            ),
        )

    def __str__(self) -> str:
        return f"{self.code}: {self.label}"

    def clean(self) -> None:
        super().clean()
        if self.catalog_id and self.catalog.organization_id != self.organization_id:
            raise ValidationError(
                {"catalog": "Catalog entry must belong to the same organization as its catalog."}
            )
        self.metadata = validate_flat_attributes(self.metadata)


class FieldAppliesTo(models.TextChoices):
    INVOICE_HEADER = "INVOICE_HEADER", "Invoice Header"
    LINE_ITEM = "LINE_ITEM", "Line Item"


class FieldSourceType(models.TextChoices):
    DB_ENTITY_FIELD = "DB_ENTITY_FIELD", "Database Entity Field"
    DB_CATALOG_SELECT = "DB_CATALOG_SELECT", "Database Catalog Select"
    OPEN_FIELD = "OPEN_FIELD", "Open Input Field"
    FIXED_DEFAULT = "FIXED_DEFAULT", "Fixed Default"


class FieldTargetMapping(models.TextChoices):
    INTERNAL_METADATA = "INTERNAL_METADATA", "Internal Metadata"
    PDF_CUSTOM_SECTION = "PDF_CUSTOM_SECTION", "PDF Custom Section"
    EMAIL_METADATA = "EMAIL_METADATA", "Email Metadata"
    CFDI_SERIES = "CFDI_SERIES", "CFDI Series"
    CFDI_EXTERNAL_ID = "CFDI_EXTERNAL_ID", "CFDI External ID"
    CFDI_PAYMENT_FORM = "CFDI_PAYMENT_FORM", "CFDI Payment Form"
    CFDI_USE = "CFDI_USE", "CFDI Use"
    CFDI_CONDITIONS = "CFDI_CONDITIONS", "CFDI Conditions"
    ITEM_SKU = "ITEM_SKU", "Item SKU"


def validate_field_key(value: str) -> None:
    if not _FIELD_KEY_RE.match(value):
        raise ValidationError(
            "Field key must start with a lowercase letter and contain only a-z, 0-9, and _.",
            code="invalid_field_key",
        )


class InvoiceFieldDefinition(TenantScopedModel):
    """Metadata schema defining company-specific invoice fields (zero dynamic DDL)."""

    key = models.CharField(max_length=64, validators=[validate_field_key])
    label = models.CharField(max_length=120)
    prompt_text = models.CharField(max_length=255, blank=True, default="")
    applies_to = models.CharField(
        max_length=20,
        choices=FieldAppliesTo.choices,
        default=FieldAppliesTo.INVOICE_HEADER,
    )
    display_order = models.PositiveIntegerField(default=0)
    is_required = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    source_type = models.CharField(max_length=24, choices=FieldSourceType.choices)
    source_config = models.JSONField(default=dict)
    target_mapping = models.CharField(
        max_length=24,
        choices=FieldTargetMapping.choices,
        default=FieldTargetMapping.INTERNAL_METADATA,
    )

    class Meta:
        ordering = ("display_order", "key", "id")
        constraints = (
            models.UniqueConstraint(
                fields=["organization", "key"],
                name="uniq_invoice_field_org_key",
            ),
        )

    def __str__(self) -> str:
        return f"{self.key} ({self.source_type} -> {self.target_mapping})"
