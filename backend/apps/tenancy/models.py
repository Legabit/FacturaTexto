"""Abstract multi-tenant base model and Phase 0 RLS verification model."""

import uuid

from django.db import models


class TenantScopedModel(models.Model):
    """Abstract base class for all organization-owned tables enforced via PostgreSQL RLS."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        related_name="%(app_label)s_%(class)s_set",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class RLSTestRecord(TenantScopedModel):
    """Concrete tenant-scoped model used to verify PostgreSQL RLS isolation."""

    label = models.CharField(max_length=100)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self) -> str:
        return f"{self.label} ({self.organization_id})"
