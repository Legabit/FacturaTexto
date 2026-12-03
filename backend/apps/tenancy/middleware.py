"""Tenant resolution middleware validating X-Organization-ID against Membership."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse, JsonResponse

from apps.accounts.models import Membership
from apps.tenancy.context import tenant_context, user_context


class TenantMiddleware:
    """Resolve X-Organization-ID header and bind PostgreSQL tenant_context."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        raw_org_id = request.headers.get("X-Organization-ID")
        if not raw_org_id:
            return self.get_response(request)

        try:
            org_uuid = uuid.UUID(raw_org_id)
        except ValueError:
            return JsonResponse(
                {"detail": "Invalid X-Organization-ID header."},
                status=403,
            )

        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return JsonResponse(
                {"detail": "Authentication required for tenant access."},
                status=403,
            )

        with user_context(user.pk):
            is_member = Membership.objects.filter(
                user_id=user.pk,
                organization_id=org_uuid,
                is_active=True,
                organization__is_active=True,
            ).exists()

        if not is_member:
            return JsonResponse(
                {"detail": "You do not have active membership in this organization."},
                status=403,
            )

        request.organization_id = org_uuid  # type: ignore[attr-defined]
        with tenant_context(org_uuid):
            return self.get_response(request)
