"""Tests for session auth, org registration, CSRF, throttling, invites, and Superadmin isolation."""

from __future__ import annotations

import uuid

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Membership, PortalRole, TeamInvite, User, WhatsAppRole
from apps.tenancy.context import tenant_context
from tests.factories import OrganizationFactory, UserFactory


@pytest.mark.django_db
def test_register_login_me_logout_and_csrf_flow() -> None:
    client = APIClient(enforce_csrf_checks=True)

    # Bootstrap CSRF token
    csrf_resp = client.get("/api/auth/csrf/")
    assert csrf_resp.status_code == 200
    csrf_token = csrf_resp.json()["csrfToken"]
    assert csrf_token

    # Mutating route without CSRF token fails 403
    no_csrf = client.post(
        "/api/auth/register/",
        data={
            "email": "founder@empresa.mx",
            "password": "SuperStrongPassword!2026",
            "full_name": "Fundador Demo",
            "phone_number": "5512345678",
            "organization_name": "Empresa Demo SA de CV",
            "rfc": "ede010101aa1",
            "tax_regime": "601",
            "postal_code": "06600",
        },
        format="json",
    )
    assert no_csrf.status_code == 403

    # Register with valid CSRF token succeeds atomically
    reg_resp = client.post(
        "/api/auth/register/",
        data={
            "email": "Founder@Empresa.mx",
            "password": "SuperStrongPassword!2026",
            "full_name": "Fundador Demo",
            "phone_number": "521 55 1234-5678",
            "organization_name": "Empresa Demo SA de CV",
            "rfc": "ede010101aa1",
            "tax_regime": "626",
            "postal_code": "06600",
        },
        format="json",
        HTTP_X_CSRFTOKEN=csrf_token,
    )
    assert reg_resp.status_code == 201
    reg_body = reg_resp.json()
    assert reg_body["user"]["email"] == "founder@empresa.mx"
    assert reg_body["user"]["phone_number"] == "+525512345678"
    assert len(reg_body["memberships"]) == 1
    assert reg_body["memberships"][0]["portal_role"] == PortalRole.ADMIN
    assert reg_body["memberships"][0]["organization_rfc"] == "EDE010101AA1"
    assert "password" not in reg_body["user"]
    assert "totp_secret" not in reg_body["user"]

    # Session cookie is HttpOnly and SameSite=Lax
    assert client.cookies["sessionid"]["httponly"] is True
    assert client.cookies["sessionid"]["samesite"] == "Lax"

    # /api/auth/me/ returns current session user
    me_resp = client.get("/api/auth/me/")
    assert me_resp.status_code == 200
    assert me_resp.json()["user"]["email"] == "founder@empresa.mx"

    # Use rotated CSRF token returned by register to logout
    rotated_csrf = reg_body["csrf_token"]
    logout_resp = client.post("/api/auth/logout/", HTTP_X_CSRFTOKEN=rotated_csrf)
    assert logout_resp.status_code == 204

    assert client.get("/api/auth/me/").status_code == 403

    # Login again with refreshed CSRF token
    csrf2 = client.get("/api/auth/csrf/").json()["csrfToken"]
    bad_login = client.post(
        "/api/auth/login/",
        data={"email": "founder@empresa.mx", "password": "wrong-password"},
        format="json",
        HTTP_X_CSRFTOKEN=csrf2,
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/auth/login/",
        data={"email": "FOUNDER@empresa.mx", "password": "SuperStrongPassword!2026"},
        format="json",
        HTTP_X_CSRFTOKEN=csrf2,
    )
    assert good_login.status_code == 200
    assert good_login.json()["user"]["email"] == "founder@empresa.mx"


@pytest.mark.django_db
def test_register_validation_rejects_bad_rfc_phone_and_duplicate_email() -> None:
    client = APIClient()
    existing = UserFactory(email="taken@empresa.mx", phone_number="+525599998888")

    resp = client.post(
        "/api/auth/register/",
        data={
            "email": existing.email,
            "password": "short",
            "full_name": "Bad",
            "phone_number": "+525599998888",
            "organization_name": "Org",
            "rfc": "BAD",
            "tax_regime": "999",
            "postal_code": "123",
        },
        format="json",
    )
    assert resp.status_code == 400
    errors = resp.json()
    for field in ("email", "password", "phone_number", "rfc", "tax_regime", "postal_code"):
        assert field in errors


@pytest.mark.django_db
def test_login_rate_limit_throttling() -> None:
    cache.clear()
    client = APIClient()
    with override_settings(
        REST_FRAMEWORK={
            "DEFAULT_AUTHENTICATION_CLASSES": [
                "rest_framework.authentication.SessionAuthentication"
            ],
            "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
            "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.ScopedRateThrottle"],
            "DEFAULT_THROTTLE_RATES": {"auth_login": "2/minute"},
        }
    ):
        for _ in range(2):
            r = client.post(
                "/api/auth/login/",
                data={"email": "none@empresa.mx", "password": "wrong"},
                format="json",
            )
            assert r.status_code == 401
        r3 = client.post(
            "/api/auth/login/",
            data={"email": "none@empresa.mx", "password": "wrong"},
            format="json",
        )
        assert r3.status_code == 429
    cache.clear()


@pytest.mark.django_db
def test_accept_invite_token_lifecycle_and_replay_protection() -> None:
    org = OrganizationFactory()
    invited = UserFactory()
    invited.set_unusable_password()
    invited.save(update_fields=["password"])

    with tenant_context(org.id):
        _invite, raw_token = TeamInvite.issue(organization=org, user=invited, invited_by=None)
        expired_invite, expired_token = TeamInvite.issue(
            organization=org,
            user=invited,
            invited_by=None,
            ttl_hours=-1,
        )
        assert expired_invite.expires_at < timezone.now()

    client = APIClient()

    # Expired token rejected
    r_exp = client.post(
        "/api/auth/accept-invite/",
        data={
            "organization_id": str(org.id),
            "token": expired_token,
            "password": "ValidPassword!2026",
        },
        format="json",
    )
    assert r_exp.status_code == 400

    # Wrong org UUID rejected by RLS
    r_wrong_org = client.post(
        "/api/auth/accept-invite/",
        data={
            "organization_id": str(uuid.uuid4()),
            "token": raw_token,
            "password": "ValidPassword!2026",
        },
        format="json",
    )
    assert r_wrong_org.status_code == 400

    # Valid invite succeeds and sets Argon2 password
    r_ok = client.post(
        "/api/auth/accept-invite/",
        data={
            "organization_id": str(org.id),
            "token": raw_token,
            "password": "ValidPassword!2026",
        },
        format="json",
    )
    assert r_ok.status_code == 200
    invited.refresh_from_db()
    assert invited.password.startswith("argon2$")
    assert invited.check_password("ValidPassword!2026")

    # Replay attempt fails
    r_replay = client.post(
        "/api/auth/accept-invite/",
        data={
            "organization_id": str(org.id),
            "token": raw_token,
            "password": "AnotherValidPassword!2026",
        },
        format="json",
    )
    assert r_replay.status_code == 400


@pytest.mark.django_db
def test_internal_admin_isolated_from_tenant_admins() -> None:
    org = OrganizationFactory()
    tenant_admin = UserFactory(is_staff=False, is_superuser=False)
    with tenant_context(org.id):
        Membership.objects.create(
            user=tenant_admin,
            organization=org,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
        )

    client = APIClient()
    client.force_login(tenant_admin)
    resp = client.get("/internal-admin/")
    assert resp.status_code in {302, 403}

    superadmin = User.objects.create_superuser(
        email="ops@facturatexto.com",
        password="OpsSuperSecretPassword!2026",
    )
    client.force_login(superadmin)
    resp_ok = client.get("/internal-admin/")
    assert resp_ok.status_code == 200


@pytest.mark.django_db
def test_permissions_helpers_and_supervisor_access() -> None:
    from django.contrib.auth.models import AnonymousUser
    from rest_framework.request import Request
    from rest_framework.test import APIRequestFactory

    from apps.accounts.permissions import (
        IsOrgAdminOrSupervisor,
        IsOrgMember,
        get_request_membership,
    )

    org = OrganizationFactory()
    sup = UserFactory()
    gen = UserFactory()
    with tenant_context(org.id):
        sup_m = Membership.objects.create(
            user=sup,
            organization=org,
            portal_role=PortalRole.SUPERVISOR,
            whatsapp_role=WhatsAppRole.NONE,
        )
        Membership.objects.create(
            user=gen,
            organization=org,
            portal_role=PortalRole.GENERATOR,
            whatsapp_role=WhatsAppRole.NONE,
            supervisor_membership=sup_m,
        )

    factory = APIRequestFactory()
    raw_anon = factory.get("/api/team/memberships/")
    raw_anon.user = AnonymousUser()
    req_anon = Request(raw_anon)
    assert get_request_membership(req_anon) is None
    assert IsOrgAdminOrSupervisor().has_permission(req_anon, None) is False  # type: ignore[arg-type]

    # Authenticated without X-Organization-ID returns 403
    c_sup = APIClient()
    c_sup.force_login(sup)
    assert c_sup.get("/api/team/memberships/").status_code == 403

    # Supervisor can list team memberships; cached membership hit
    headers = {"HTTP_X_ORGANIZATION_ID": str(org.id)}
    assert c_sup.get("/api/team/memberships/", **headers).status_code == 200

    with tenant_context(org.id):
        raw_ok = factory.get("/api/team/memberships/")
        raw_ok.organization_id = org.id  # type: ignore[attr-defined]
        req_ok = Request(raw_ok)
        req_ok._user = sup  # type: ignore[attr-defined]
        assert IsOrgMember().has_permission(req_ok, None) is True  # type: ignore[arg-type]
        assert get_request_membership(req_ok) == sup_m
        assert IsOrgAdminOrSupervisor().has_permission(req_ok, None) is True  # type: ignore[arg-type]

        raw_outsider = factory.get("/api/team/memberships/")
        raw_outsider.organization_id = org.id  # type: ignore[attr-defined]
        req_outsider = Request(raw_outsider)
        req_outsider._user = UserFactory()  # type: ignore[attr-defined]
        assert IsOrgMember().has_permission(req_outsider, None) is False  # type: ignore[arg-type]

    c_gen = APIClient()
    c_gen.force_login(gen)
    assert c_gen.get("/api/team/memberships/", **headers).status_code == 403
