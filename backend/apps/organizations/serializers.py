"""Explicitly allowlisted serializers for Organization fiscal profile and logo upload."""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.core.aws import generate_presigned_get_url
from apps.core.validators import (
    normalize_rfc,
    validate_postal_code,
    validate_rfc,
    validate_sat_tax_regime,
)
from apps.organizations.models import Organization


class OrganizationProfileSerializer(serializers.ModelSerializer[Organization]):
    logo_url = serializers.SerializerMethodField()

    class Meta:
        model = Organization
        fields = (
            "id",
            "name",
            "rfc",
            "tax_regime",
            "postal_code",
            "reply_to_email",
            "cc_email",
            "logo_s3_key",
            "logo_url",
            "billing_status",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "logo_s3_key",
            "logo_url",
            "billing_status",
            "is_active",
            "created_at",
            "updated_at",
        )

    def get_logo_url(self, obj: Organization) -> str | None:
        if not obj.logo_s3_key:
            return None
        return generate_presigned_get_url(key=obj.logo_s3_key, expires_in=60)

    def validate_rfc(self, value: str) -> str:
        normalized = normalize_rfc(value)
        try:
            validate_rfc(normalized)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return normalized

    def validate_tax_regime(self, value: str) -> str:
        cleaned = value.strip()
        try:
            validate_sat_tax_regime(cleaned)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return cleaned

    def validate_postal_code(self, value: str) -> str:
        cleaned = value.strip()
        try:
            validate_postal_code(cleaned)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return cleaned


class OrganizationLogoUploadSerializer(serializers.Serializer[dict[str, object]]):
    file = serializers.FileField()


class OrganizationLogoResponseSerializer(serializers.Serializer[dict[str, str]]):
    logo_s3_key = serializers.CharField()
    logo_url = serializers.URLField()
