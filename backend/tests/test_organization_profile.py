"""Tests for Organization Fiscal Profile RBAC and LocalStack S3 Logo Upload."""

from __future__ import annotations

import io
import urllib.request

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import Membership, PortalRole, WhatsAppRole
from apps.core.aws import get_s3_client
from apps.tenancy.context import tenant_context
from tests.factories import OrganizationFactory, UserFactory


def _make_png_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (32, 32), color=(16, 185, 129))
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.django_db
def test_organization_profile_rbac_and_validation() -> None:
    org = OrganizationFactory(rfc="EDE010101AA1", tax_regime="601", postal_code="06600")
    admin_user = UserFactory()
    viewer_user = UserFactory()

    with tenant_context(org.id):
        Membership.objects.create(
            user=admin_user,
            organization=org,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
        )
        Membership.objects.create(
            user=viewer_user,
            organization=org,
            portal_role=PortalRole.VIEWER,
            whatsapp_role=WhatsAppRole.NONE,
        )

    headers = {"HTTP_X_ORGANIZATION_ID": str(org.id)}

    # Viewer can GET but cannot PATCH
    viewer_client = APIClient()
    viewer_client.force_login(viewer_user)
    assert viewer_client.get("/api/organization/", **headers).status_code == 200
    assert (
        viewer_client.patch(
            "/api/organization/",
            data={"name": "Tampered"},
            format="json",
            **headers,
        ).status_code
        == 403
    )

    # Admin can PATCH valid RESICO profile
    admin_client = APIClient()
    admin_client.force_login(admin_user)
    patch_ok = admin_client.patch(
        "/api/organization/",
        data={
            "name": "Empresa Actualizada SA de CV",
            "rfc": "eas990101ab2",
            "tax_regime": "626",
            "postal_code": "64000",
            "reply_to_email": "facturas@empresa.mx",
            "cc_email": "contabilidad@empresa.mx",
        },
        format="json",
        **headers,
    )
    assert patch_ok.status_code == 200
    body = patch_ok.json()
    assert body["rfc"] == "EAS990101AB2"
    assert body["tax_regime"] == "626"
    assert body["postal_code"] == "64000"
    assert body["logo_url"] is None

    # Invalid RFC / tax_regime / postal_code rejected
    patch_bad = admin_client.patch(
        "/api/organization/",
        data={"rfc": "INVALID", "tax_regime": "999", "postal_code": "123"},
        format="json",
        **headers,
    )
    assert patch_bad.status_code == 400
    assert set(patch_bad.json().keys()) == {"rfc", "tax_regime", "postal_code"}


@pytest.mark.django_db
def test_organization_logo_upload_to_localstack_s3_and_malicious_upload_rejection() -> None:
    org = OrganizationFactory()
    admin_user = UserFactory()
    viewer_user = UserFactory()

    with tenant_context(org.id):
        Membership.objects.create(
            user=admin_user,
            organization=org,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
        )
        Membership.objects.create(
            user=viewer_user,
            organization=org,
            portal_role=PortalRole.VIEWER,
            whatsapp_role=WhatsAppRole.NONE,
        )

    headers = {"HTTP_X_ORGANIZATION_ID": str(org.id)}
    admin_client = APIClient()
    admin_client.force_login(admin_user)

    # SVG / XSS upload rejected
    svg_upload = SimpleUploadedFile(
        "evil.svg",
        b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"></svg>',
        content_type="image/svg+xml",
    )
    r_svg = admin_client.post(
        "/api/organization/logo/",
        data={"file": svg_upload},
        format="multipart",
        **headers,
    )
    assert r_svg.status_code == 400

    # Oversized upload (> 2 MB) rejected
    big_upload = SimpleUploadedFile("big.png", b"\x89PNG" + (b"0" * (2 * 1024 * 1024 + 10)))
    r_big = admin_client.post(
        "/api/organization/logo/",
        data={"file": big_upload},
        format="multipart",
        **headers,
    )
    assert r_big.status_code == 400

    # Valid PNG upload persists in LocalStack S3 and returns working 60s presigned URL
    png_bytes = _make_png_bytes()
    good_upload = SimpleUploadedFile("logo.png", png_bytes, content_type="image/png")
    r_ok = admin_client.post(
        "/api/organization/logo/",
        data={"file": good_upload},
        format="multipart",
        **headers,
    )
    assert r_ok.status_code == 200
    data = r_ok.json()
    expected_key = f"tenants/{org.id}/assets/logo.png"
    assert data["logo_s3_key"] == expected_key
    assert "X-Amz-Expires=60" in data["logo_url"]

    with urllib.request.urlopen(data["logo_url"], timeout=5) as fetched:  # noqa: S310
        assert fetched.status == 200
        assert fetched.read() == png_bytes

    # Cleanup S3 object
    get_s3_client().delete_object(Bucket="facturatexto-fiscal-local", Key=expected_key)

    # Viewer cannot upload logo
    viewer_client = APIClient()
    viewer_client.force_login(viewer_user)
    r_forbidden = viewer_client.post(
        "/api/organization/logo/",
        data={"file": SimpleUploadedFile("logo.png", png_bytes, content_type="image/png")},
        format="multipart",
        **headers,
    )
    assert r_forbidden.status_code == 403
