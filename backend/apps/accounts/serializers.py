"""Explicitly allowlisted serializers for authentication and team management."""

from __future__ import annotations

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.accounts.models import Membership, PortalRole, User, WhatsAppRole
from apps.core.phone import InvalidPhoneNumberError, normalize_mx_phone
from apps.core.validators import (
    normalize_rfc,
    validate_postal_code,
    validate_rfc,
    validate_sat_tax_regime,
)


class CsrfTokenSerializer(serializers.Serializer[dict[str, str]]):
    csrf_token = serializers.CharField(source="csrfToken")


class UserSummarySerializer(serializers.ModelSerializer[User]):
    class Meta:
        model = User
        fields = ("id", "email", "full_name", "phone_number")
        read_only_fields = ("id", "email", "full_name", "phone_number")


class MembershipSummarySerializer(serializers.ModelSerializer[Membership]):
    organization_name = serializers.CharField(source="organization.name", read_only=True)
    organization_rfc = serializers.CharField(source="organization.rfc", read_only=True)

    class Meta:
        model = Membership
        fields = (
            "id",
            "organization_id",
            "organization_name",
            "organization_rfc",
            "portal_role",
            "whatsapp_role",
            "is_active",
        )


class AuthSessionSerializer(serializers.Serializer[dict[str, object]]):
    user = UserSummarySerializer()
    memberships = MembershipSummarySerializer(many=True)
    csrf_token = serializers.CharField(source="csrfToken")


class RegisterOrganizationSerializer(serializers.Serializer[dict[str, str]]):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=12, max_length=128)
    full_name = serializers.CharField(max_length=255)
    phone_number = serializers.CharField(max_length=32, required=False, allow_blank=True)
    organization_name = serializers.CharField(max_length=255)
    rfc = serializers.CharField(max_length=13)
    tax_regime = serializers.CharField(max_length=10, default="601")
    postal_code = serializers.CharField(max_length=5)

    def validate_email(self, value: str) -> str:
        normalized = value.strip().lower()
        if User.objects.filter(email=normalized).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return normalized

    def validate_password(self, value: str) -> str:
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages)) from exc
        return value

    def validate_phone_number(self, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            return ""
        try:
            normalized = normalize_mx_phone(stripped)
        except InvalidPhoneNumberError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        if User.objects.filter(phone_number=normalized).exists():
            raise serializers.ValidationError("This phone number is already registered.")
        return normalized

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


class LoginSerializer(serializers.Serializer[dict[str, str]]):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class AcceptInviteSerializer(serializers.Serializer[dict[str, str]]):
    organization_id = serializers.UUIDField()
    token = serializers.CharField(max_length=128)
    password = serializers.CharField(write_only=True, min_length=12, max_length=128)

    def validate_password(self, value: str) -> str:
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages)) from exc
        return value


class TeamMembershipSerializer(serializers.ModelSerializer[Membership]):
    email = serializers.EmailField(source="user.email", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone_number = serializers.CharField(
        source="user.phone_number", read_only=True, allow_null=True
    )
    supervisor_email = serializers.EmailField(
        source="supervisor_membership.user.email",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Membership
        fields = (
            "id",
            "user_id",
            "email",
            "full_name",
            "phone_number",
            "portal_role",
            "whatsapp_role",
            "supervisor_membership",
            "supervisor_email",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "user_id", "created_at", "updated_at")


class TeamMembershipCreateSerializer(serializers.Serializer[dict[str, object]]):
    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    phone_number = serializers.CharField(
        max_length=32,
        required=False,
        allow_blank=True,
        allow_null=True,
        default=None,
    )
    portal_role = serializers.ChoiceField(choices=PortalRole.choices, default=PortalRole.NONE)
    whatsapp_role = serializers.ChoiceField(
        choices=WhatsAppRole.choices,
        default=WhatsAppRole.NONE,
    )
    supervisor_membership = serializers.UUIDField(required=False, allow_null=True, default=None)
    send_invite = serializers.BooleanField(required=False, default=True)

    def validate_email(self, value: str) -> str:
        return value.strip().lower()

    def validate_phone_number(self, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return normalize_mx_phone(stripped)
        except InvalidPhoneNumberError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class TeamMembershipUpdateSerializer(serializers.Serializer[dict[str, object]]):
    full_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    phone_number = serializers.CharField(
        max_length=32,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    portal_role = serializers.ChoiceField(choices=PortalRole.choices, required=False)
    whatsapp_role = serializers.ChoiceField(choices=WhatsAppRole.choices, required=False)
    supervisor_membership = serializers.UUIDField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False)

    def validate_phone_number(self, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return normalize_mx_phone(stripped)
        except InvalidPhoneNumberError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class SupervisorOptionSerializer(serializers.ModelSerializer[Membership]):
    email = serializers.EmailField(source="user.email", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = Membership
        fields = ("id", "email", "full_name", "portal_role", "whatsapp_role")
