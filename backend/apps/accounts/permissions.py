"""DRF multi-tenant role-based permission classes."""

from __future__ import annotations

import uuid

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.accounts.models import Membership, PortalRole


def get_request_org_id(request: Request) -> uuid.UUID:
    """Return active organization UUID attached by TenantMiddleware."""
    return request.organization_id  # type: ignore[attr-defined, no-any-return]


def get_request_membership(request: Request) -> Membership | None:
    """Resolve and cache active Membership for the authenticated user & active org."""
    cached = getattr(request, "_active_membership", None)
    if isinstance(cached, Membership):
        return cached

    org_id = getattr(request, "organization_id", None)
    user = request.user
    if org_id is None or not user or not user.is_authenticated:
        return None

    membership = (
        Membership.objects.select_related("organization", "user")
        .filter(
            user_id=user.pk,
            organization_id=org_id,
            is_active=True,
            organization__is_active=True,
        )
        .first()
    )
    if membership is not None:
        request._active_membership = membership  # type: ignore[attr-defined]
    return membership


class IsOrgMember(BasePermission):
    """Requires authenticated user with active Membership in X-Organization-ID."""

    message = "Active organization membership required (send X-Organization-ID)."

    def has_permission(self, request: Request, view: APIView) -> bool:
        return get_request_membership(request) is not None


class IsOrgAdmin(BasePermission):
    """Requires active organization membership with portal_role=ADMIN."""

    message = "Organization Admin privileges required."

    def has_permission(self, request: Request, view: APIView) -> bool:
        membership = get_request_membership(request)
        return membership is not None and membership.portal_role == PortalRole.ADMIN


class IsOrgAdminOrSupervisor(BasePermission):
    """Requires active organization membership with ADMIN or SUPERVISOR portal role."""

    message = "Organization Admin or Supervisor privileges required."

    def has_permission(self, request: Request, view: APIView) -> bool:
        membership = get_request_membership(request)
        if membership is None:
            return False
        return membership.portal_role in {PortalRole.ADMIN, PortalRole.SUPERVISOR}
