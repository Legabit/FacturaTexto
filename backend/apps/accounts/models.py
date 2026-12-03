"""Custom User and Membership governance models."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import timedelta
from typing import Any, ClassVar

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.core.phone import normalize_mx_phone, validate_mx_phone
from apps.organizations.models import Organization
from apps.tenancy.models import TenantScopedModel


class PortalRole(models.TextChoices):
    ADMIN = "ADMIN", "Admin"
    SUPERVISOR = "SUPERVISOR", "Supervisor"
    GENERATOR = "GENERATOR", "Generator"
    VIEWER = "VIEWER", "Viewer"
    NONE = "NONE", "None"


class WhatsAppRole(models.TextChoices):
    SUPERVISOR = "SUPERVISOR", "Supervisor"
    GENERATOR = "GENERATOR", "Generator"
    NONE = "NONE", "None"


class UserManager(BaseUserManager["User"]):
    """Manager for platform users authenticated by lowercase email."""

    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra_fields: Any) -> User:
        if not email or not email.strip():
            raise ValueError("Users must have a valid email address.")

        normalized_email = self.normalize_email(email).strip().lower()
        raw_phone = extra_fields.pop("phone_number", None)
        normalized_phone = (
            normalize_mx_phone(raw_phone)
            if isinstance(raw_phone, str) and raw_phone.strip()
            else None
        )

        user = self.model(
            email=normalized_email,
            phone_number=normalized_phone,
            **extra_fields,
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields: Any) -> User:
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(
        self, email: str, password: str | None = None, **extra_fields: Any
    ) -> User:
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Unified omnichannel user identity (email + optional normalized Mexican E.164 phone)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    phone_number = models.CharField(
        max_length=16,
        unique=True,
        null=True,
        blank=True,
        validators=[validate_mx_phone],
    )
    full_name = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    totp_secret = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    class Meta:
        constraints = (
            models.UniqueConstraint(
                Lower("email"),
                name="uniq_user_email_lower",
            ),
        )

    def clean(self) -> None:
        super().clean()
        if self.email:
            self.email = self.email.strip().lower()
        if isinstance(self.phone_number, str):
            stripped = self.phone_number.strip()
            self.phone_number = normalize_mx_phone(stripped) if stripped else None

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.email:
            self.email = self.email.strip().lower()
        if isinstance(self.phone_number, str):
            stripped = self.phone_number.strip()
            self.phone_number = normalize_mx_phone(stripped) if stripped else None
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.email


class Membership(models.Model):
    """Tenant membership binding portal/WhatsApp roles and 1-to-1 supervisor governance."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memberships")
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    portal_role = models.CharField(
        max_length=20,
        choices=PortalRole.choices,
        default=PortalRole.NONE,
    )
    whatsapp_role = models.CharField(
        max_length=20,
        choices=WhatsAppRole.choices,
        default=WhatsAppRole.NONE,
    )
    supervisor_membership = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="subordinate_memberships",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["user", "organization"],
                name="uniq_membership_user_org",
            ),
            models.UniqueConstraint(
                fields=["id", "organization"],
                name="uniq_membership_id_org",
            ),
            models.CheckConstraint(
                condition=(
                    Q(is_active=False)
                    | (
                        ~Q(portal_role=PortalRole.GENERATOR)
                        & ~Q(whatsapp_role=WhatsAppRole.GENERATOR)
                    )
                    | Q(supervisor_membership__isnull=False)
                ),
                name="chk_membership_generator_requires_supervisor",
            ),
            models.CheckConstraint(
                condition=Q(supervisor_membership__isnull=True)
                | ~Q(supervisor_membership=models.F("id")),
                name="chk_membership_no_self_supervision",
            ),
        )

    def __str__(self) -> str:
        return f"{self.user_id}@{self.organization_id} ({self.portal_role}/{self.whatsapp_role})"

    @property
    def has_supervisor_authority(self) -> bool:
        return self.is_active and (
            self.portal_role in {PortalRole.ADMIN, PortalRole.SUPERVISOR}
            or self.whatsapp_role == WhatsAppRole.SUPERVISOR
        )

    @property
    def is_generator(self) -> bool:
        return (
            self.portal_role == PortalRole.GENERATOR or self.whatsapp_role == WhatsAppRole.GENERATOR
        )

    def clean(self) -> None:
        super().clean()
        if self.is_active and self.is_generator and self.supervisor_membership_id is None:
            raise ValidationError(
                {"supervisor_membership": "Active Generators must have an assigned Supervisor."}
            )

        if self.supervisor_membership is not None:
            if self.supervisor_membership_id == self.id:
                raise ValidationError(
                    {"supervisor_membership": "A membership cannot supervise itself."}
                )
            if self.supervisor_membership.organization_id != self.organization_id:
                raise ValidationError(
                    {"supervisor_membership": ("Supervisor must belong to the same organization.")}
                )
            if not self.supervisor_membership.has_supervisor_authority:
                raise ValidationError(
                    {
                        "supervisor_membership": (
                            "Assigned supervisor must be active and hold "
                            "Supervisor or Admin authority."
                        )
                    }
                )

        if not self._state.adding and not self.has_supervisor_authority:
            has_active_generators = (
                Membership.objects.filter(supervisor_membership_id=self.pk, is_active=True)
                .filter(
                    Q(portal_role=PortalRole.GENERATOR) | Q(whatsapp_role=WhatsAppRole.GENERATOR)
                )
                .exists()
            )
            if has_active_generators:
                raise ValidationError(
                    "Cannot deactivate or demote a Supervisor while active Generators "
                    "remain linked."
                )


class TeamInvite(TenantScopedModel):
    """Single-use SHA-256-hashed invitation token for portal password setup."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="team_invites")
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    invited_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sent_team_invites",
    )

    class Meta:
        ordering = ("-created_at", "id")

    def __str__(self) -> str:
        return f"Invite({self.user_id}@{self.organization_id})"

    @staticmethod
    def hash_token(raw_token: str) -> str:
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    @classmethod
    def issue(
        cls,
        *,
        organization: Organization,
        user: User,
        invited_by: User | None,
        ttl_hours: int = 72,
    ) -> tuple[TeamInvite, str]:
        raw_token = secrets.token_urlsafe(32)
        invite = cls.objects.create(
            organization=organization,
            user=user,
            token_hash=cls.hash_token(raw_token),
            expires_at=timezone.now() + timedelta(hours=ttl_hours),
            invited_by=invited_by,
        )
        return invite, raw_token
