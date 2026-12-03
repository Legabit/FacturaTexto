"""CRUD, RLS, IDOR, and SQLi negative tests for Customer & ItemTemplate APIs."""

from __future__ import annotations

import pytest
from django.db import ProgrammingError, transaction
from rest_framework.test import APIClient

from apps.accounts.models import Membership, PortalRole, WhatsAppRole
from apps.catalogs.models import Customer, ItemTemplate
from apps.tenancy.context import tenant_context
from tests.factories import OrganizationFactory, UserFactory


@pytest.mark.django_db
def test_customer_and_item_template_crud_rls_idor_and_sqli() -> None:
    org_a = OrganizationFactory()
    org_b = OrganizationFactory()
    admin_a = UserFactory()
    viewer_a = UserFactory()
    admin_b = UserFactory()

    with tenant_context(org_a.id):
        Membership.objects.create(
            user=admin_a,
            organization=org_a,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
        )
        Membership.objects.create(
            user=viewer_a,
            organization=org_a,
            portal_role=PortalRole.VIEWER,
            whatsapp_role=WhatsAppRole.NONE,
        )

    with tenant_context(org_b.id):
        Membership.objects.create(
            user=admin_b,
            organization=org_b,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
        )
        cust_b = Customer.objects.create(
            organization=org_b,
            rfc="BBB010101BB1",
            legal_name="Cliente B SA de CV",
            tax_regime="601",
            postal_code="01000",
            email="b@cliente.mx",
        )
        item_b = ItemTemplate.objects.create(
            organization=org_b,
            name="Servicio B",
            description="Servicio secreto de B",
            sat_product_key="80101500",
            sat_unit_key="E48",
            default_unit_price="500.00",
            tax_config={"iva_mode": "STANDARD_16", "apply_resico_isr_retention": False},
        )

    headers_a = {"HTTP_X_ORGANIZATION_ID": str(org_a.id)}
    client = APIClient()
    client.force_login(admin_a)

    # Create Customer in Org A
    r_cust = client.post(
        "/api/customers/",
        data={
            "rfc": "aaa010101aa1",
            "legal_name": "Cliente A SA de CV",
            "tax_regime": "601",
            "postal_code": "06600",
            "email": "facturas@clientea.mx",
            "internal_code": "CUST-A-01",
            "default_payment_form": "03",
            "default_cfdi_use": "G03",
            "credit_days": 30,
            "extra_attributes": {"branch": "CDMX", "vip": True},
        },
        format="json",
        **headers_a,
    )
    assert r_cust.status_code == 201
    assert r_cust.json()["rfc"] == "AAA010101AA1"

    # Create RESICO + IEPS ItemTemplate in Org A
    r_item = client.post(
        "/api/item-templates/",
        data={
            "name": "Consultoria RESICO",
            "description": "Consultoria estrategica mensual",
            "sku": "CONS-001",
            "sat_product_key": "80101500",
            "sat_unit_key": "e48",
            "default_unit_price": "1000.0000",
            "tax_config": {
                "iva_mode": "STANDARD_16",
                "apply_resico_isr_retention": True,
                "ieps_type": "NONE",
                "ieps_rate": "0.00",
            },
        },
        format="json",
        **headers_a,
    )
    assert r_item.status_code == 201
    preview = r_item.json()["sample_tax_preview"]
    assert preview["subtotal"] == "1000.00"
    assert preview["iva_amount"] == "160.00"
    assert preview["isr_retention_amount"] == "12.50"
    assert preview["total"] == "1147.50"

    # Cross-tenant IDOR: Org A admin cannot read, patch, or delete Org B objects
    assert client.get(f"/api/customers/{cust_b.id}/", **headers_a).status_code == 404
    assert (
        client.patch(
            f"/api/customers/{cust_b.id}/",
            data={"legal_name": "Hacked"},
            format="json",
            **headers_a,
        ).status_code
        == 404
    )
    assert client.delete(f"/api/customers/{cust_b.id}/", **headers_a).status_code == 404
    assert client.get(f"/api/item-templates/{item_b.id}/", **headers_a).status_code == 404

    # Tampered X-Organization-ID pointing to Org B returns 403
    tampered_headers = {"HTTP_X_ORGANIZATION_ID": str(org_b.id)}
    assert client.get("/api/customers/", **tampered_headers).status_code == 403
    assert client.get("/api/item-templates/", **tampered_headers).status_code == 403

    # SQLi search payloads never error or leak Org B records
    for sqli_payload in (
        "' OR 1=1 --",
        '"; DROP TABLE catalogs_customer; --',
        "%' OR '1'='1",
    ):
        r_sqli_cust = client.get("/api/customers/", {"search": sqli_payload}, **headers_a)
        assert r_sqli_cust.status_code == 200
        assert r_sqli_cust.json() == []

        r_sqli_item = client.get("/api/item-templates/", {"search": sqli_payload}, **headers_a)
        assert r_sqli_item.status_code == 200
        assert r_sqli_item.json() == []

    # Viewer has read-only access
    viewer_client = APIClient()
    viewer_client.force_login(viewer_a)
    assert len(viewer_client.get("/api/customers/", **headers_a).json()) == 1
    assert (
        viewer_client.post(
            "/api/customers/",
            data={
                "rfc": "CCC010101CC1",
                "legal_name": "No Perm",
                "tax_regime": "601",
                "postal_code": "06600",
                "email": "no@perm.mx",
            },
            format="json",
            **headers_a,
        ).status_code
        == 403
    )

    # PostgreSQL RLS blocks unscoped reads/writes directly
    assert Customer.objects.count() == 0
    assert ItemTemplate.objects.count() == 0
    with pytest.raises(ProgrammingError), transaction.atomic():
        Customer.objects.create(
            organization=org_a,
            rfc="DDD010101DD1",
            legal_name="Bypass",
            tax_regime="601",
            postal_code="06600",
            email="bypass@test.mx",
        )
