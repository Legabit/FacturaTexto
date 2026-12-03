"""Organization tenant root model."""

import uuid

from django.db import models


class BillingStatus(models.TextChoices):
    TRIAL = "TRIAL", "Trial"
    ACTIVE = "ACTIVE", "Active"
    PAST_DUE = "PAST_DUE", "Past Due"
    SUSPENDED = "SUSPENDED", "Suspended"
    CANCELLED = "CANCELLED", "Cancelled"


class Organization(models.Model):
    """Multi-tenant organization root entity."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    rfc = models.CharField(max_length=13, blank=True, default="")
    tax_regime = models.CharField(max_length=10, blank=True, default="")
    postal_code = models.CharField(max_length=5, blank=True, default="")
    provider_org_id = models.CharField(max_length=128, null=True, blank=True, unique=True)
    csd_serial = models.CharField(max_length=64, blank=True, default="")
    csd_valid_until = models.DateTimeField(null=True, blank=True)
    manifest_signed_at = models.DateTimeField(null=True, blank=True)
    reply_to_email = models.EmailField(blank=True, default="")
    cc_email = models.EmailField(blank=True, default="")
    logo_s3_key = models.CharField(max_length=512, blank=True, default="")
    billing_status = models.CharField(
        max_length=20,
        choices=BillingStatus.choices,
        default=BillingStatus.TRIAL,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name", "id")

    def __str__(self) -> str:
        return f"{self.name} ({self.id})"
