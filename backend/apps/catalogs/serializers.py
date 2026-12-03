"""Explicitly allowlisted serializers for Customer, ItemTemplate, Catalogs & Custom Fields."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any, cast

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.catalogs.custom_fields import CustomFieldEngine, CustomFieldValidationError
from apps.catalogs.models import (
    Customer,
    InvoiceFieldDefinition,
    ItemTemplate,
    OrganizationCatalog,
    OrganizationCatalogEntry,
    validate_flat_attributes,
)
from apps.catalogs.tax import (
    TaxCalculatorService,
    TaxConfigurationError,
    validate_tax_config,
)
from apps.core.validators import normalize_rfc


class CustomerSerializer(serializers.ModelSerializer[Customer]):
    class Meta:
        model = Customer
        fields = (
            "id",
            "rfc",
            "legal_name",
            "tax_regime",
            "postal_code",
            "email",
            "internal_code",
            "default_payment_form",
            "default_cfdi_use",
            "credit_days",
            "extra_attributes",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_rfc(self, value: str) -> str:
        normalized = normalize_rfc(value)
        org_id = cast(uuid.UUID, self.context["organization_id"])
        qs = Customer.objects.filter(organization_id=org_id, rfc=normalized)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A customer with this RFC already exists.")
        return normalized

    def validate_extra_attributes(self, value: Any) -> dict[str, str | int | float | bool]:
        try:
            return validate_flat_attributes(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc


class ItemTemplateSerializer(serializers.ModelSerializer[ItemTemplate]):
    sample_tax_preview = serializers.SerializerMethodField()

    class Meta:
        model = ItemTemplate
        fields = (
            "id",
            "name",
            "description",
            "sku",
            "sat_product_key",
            "sat_unit_key",
            "default_unit_price",
            "tax_config",
            "sample_tax_preview",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "sample_tax_preview", "created_at", "updated_at")

    def validate_sat_unit_key(self, value: str) -> str:
        return value.strip().upper()

    def validate_tax_config(self, value: Any) -> dict[str, Any]:
        try:
            cfg = validate_tax_config(value)
        except TaxConfigurationError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return {
            "iva_mode": cfg.iva_mode.value,
            "apply_resico_isr_retention": cfg.apply_resico_isr_retention,
            "ieps_type": cfg.ieps_type.value,
            "ieps_rate": str(cfg.ieps_rate),
        }

    def get_sample_tax_preview(self, obj: ItemTemplate) -> dict[str, str]:
        cfg = validate_tax_config(obj.tax_config)
        res = TaxCalculatorService.calculate_line(
            quantity=Decimal("1"),
            unit_price=obj.default_unit_price,
            config=cfg,
        )
        return {
            "subtotal": str(res.subtotal),
            "ieps_amount": str(res.ieps_amount),
            "iva_amount": str(res.iva_amount),
            "isr_retention_amount": str(res.isr_retention_amount),
            "total": str(res.total),
        }


class OrganizationCatalogEntrySerializer(serializers.ModelSerializer[OrganizationCatalogEntry]):
    class Meta:
        model = OrganizationCatalogEntry
        fields = (
            "id",
            "catalog_id",
            "code",
            "label",
            "metadata",
            "display_order",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "catalog_id", "created_at", "updated_at")

    def validate_code(self, value: str) -> str:
        cleaned = value.strip()
        catalog = self.context["catalog"]
        qs = OrganizationCatalogEntry.objects.filter(catalog=catalog, code=cleaned)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Entry code already exists in this catalog.")
        return cleaned

    def validate_metadata(self, value: Any) -> dict[str, str | int | float | bool]:
        try:
            return validate_flat_attributes(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc


class OrganizationCatalogSerializer(serializers.ModelSerializer[OrganizationCatalog]):
    entry_count = serializers.IntegerField(source="entries.count", read_only=True)

    class Meta:
        model = OrganizationCatalog
        fields = (
            "id",
            "slug",
            "name",
            "description",
            "is_active",
            "entry_count",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "entry_count", "created_at", "updated_at")

    def validate_slug(self, value: str) -> str:
        cleaned = value.strip().lower()
        org_id = cast(uuid.UUID, self.context["organization_id"])
        qs = OrganizationCatalog.objects.filter(organization_id=org_id, slug=cleaned)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A catalog with this slug already exists.")
        return cleaned


class InvoiceFieldDefinitionSerializer(serializers.ModelSerializer[InvoiceFieldDefinition]):
    class Meta:
        model = InvoiceFieldDefinition
        fields = (
            "id",
            "key",
            "label",
            "prompt_text",
            "applies_to",
            "display_order",
            "is_required",
            "is_active",
            "source_type",
            "source_config",
            "target_mapping",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_key(self, value: str) -> str:
        cleaned = value.strip()
        org_id = cast(uuid.UUID, self.context["organization_id"])
        qs = InvoiceFieldDefinition.objects.filter(organization_id=org_id, key=cleaned)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A field definition with this key already exists.")
        return cleaned

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        org_id = cast(uuid.UUID, self.context["organization_id"])
        source_type = attrs.get(
            "source_type",
            self.instance.source_type if self.instance is not None else None,
        )
        source_config = attrs.get(
            "source_config",
            self.instance.source_config if self.instance is not None else {},
        )
        if source_type is not None:
            try:
                attrs["source_config"] = CustomFieldEngine.validate_definition_config(
                    source_type=str(source_type),
                    source_config=source_config,
                    organization_id=org_id,
                )
            except CustomFieldValidationError as exc:
                raise serializers.ValidationError({"source_config": str(exc)}) from exc
        return attrs


class CustomFieldPreviewRequestSerializer(serializers.Serializer[dict[str, Any]]):
    customer_id = serializers.UUIDField(required=False, allow_null=True)
    item_template_id = serializers.UUIDField(required=False, allow_null=True)
    inputs = serializers.DictField(child=serializers.JSONField(), default=dict)


class ResolvedFieldItemSerializer(serializers.Serializer[dict[str, str]]):
    key = serializers.CharField()
    target_mapping = serializers.CharField()
    raw_value = serializers.CharField()
    formatted_value = serializers.CharField()

    def get_fields(self) -> dict[str, serializers.Field[Any, Any, Any, Any]]:
        fields = super().get_fields()
        fields["label"] = serializers.CharField()
        return fields


class CustomFieldPreviewResponseSerializer(serializers.Serializer[dict[str, Any]]):
    resolved = ResolvedFieldItemSerializer(many=True)
