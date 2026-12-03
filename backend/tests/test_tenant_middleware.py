"""Tests for TenantMiddleware X-Organization-ID validation and Membership enforcement."""

from __future__ import annotations

import uuid

import pytest
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.test import RequestFactory

from apps.accounts.models import Membership, PortalRole, WhatsAppRole
from apps.tenancy.context import get_current_org_id, tenant_context
from apps.tenancy.middleware import TenantMiddleware
from apps.tenancy.models import RLSTestRecord
from tests.factories import OrganizationFactory, UserFactory


def _make_middleware(records_seen: list[int]) -> TenantMiddleware:
    def view(request: HttpRequest) -> HttpResponse:
        records_seen.append(RLSTestRecord.objects.count())
        return JsonResponse({"org_id": str(get_current_org_id())})

    return TenantMiddleware(view)


@pytest.mark.django_db
def test_middleware_without_header_passes_through_without_org_context() -> None:
    seen: list[int] = []
    middleware = _make_middleware(seen)
    req = RequestFactory().get("/api/health/")
    resp = middleware(req)
    assert resp.status_code == 200
    assert seen == [0]
    assert get_current_org_id() is None


@pytest.mark.django_db
def test_middleware_rejects_invalid_uuid_and_unauthenticated_requests() -> None:
    middleware = _make_middleware([])

    req_bad = RequestFactory().get("/api/health/", HTTP_X_ORGANIZATION_ID="not-a-uuid")
    resp_bad = middleware(req_bad)
    assert resp_bad.status_code == 403

    req_anon = RequestFactory().get("/api/health/", HTTP_X_ORGANIZATION_ID=str(uuid.uuid4()))
    resp_anon = middleware(req_anon)
    assert resp_anon.status_code == 403


@pytest.mark.django_db
def test_middleware_rejects_non_member_or_inactive_org_and_allows_active_member() -> None:
    org_a = OrganizationFactory(is_active=True)
    org_b = OrganizationFactory(is_active=True)
    org_inactive = OrganizationFactory(is_active=False)
    user = UserFactory()

    with tenant_context(org_a.id):
        Membership.objects.create(
            user=user,
            organization=org_a,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
            is_active=True,
        )
        RLSTestRecord.objects.create(organization=org_a, label="a-item")

    with tenant_context(org_b.id):
        RLSTestRecord.objects.create(organization=org_b, label="b-item")

    with tenant_context(org_inactive.id):
        Membership.objects.create(
            user=user,
            organization=org_inactive,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
            is_active=True,
        )

    seen: list[int] = []
    middleware = _make_middleware(seen)

    # Non-member org_b -> 403
    req_forbidden = RequestFactory().get("/api/health/", HTTP_X_ORGANIZATION_ID=str(org_b.id))
    req_forbidden.user = user
    assert middleware(req_forbidden).status_code == 403

    # Inactive organization -> 403
    req_inactive = RequestFactory().get("/api/health/", HTTP_X_ORGANIZATION_ID=str(org_inactive.id))
    req_inactive.user = user
    assert middleware(req_inactive).status_code == 403

    # Active member org_a -> 200 and strictly scoped RLS count == 1
    req_ok = RequestFactory().get("/api/health/", HTTP_X_ORGANIZATION_ID=str(org_a.id))
    req_ok.user = user
    resp_ok = middleware(req_ok)
    assert resp_ok.status_code == 200
    assert seen == [1]
    assert getattr(req_ok, "organization_id", None) == org_a.id
    assert get_current_org_id() is None
