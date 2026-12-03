"""Tests for Team & Whitelist API, 1-to-1 supervisor rules, and LocalStack SES invites."""

from __future__ import annotations

import uuid

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import Membership, PortalRole, TeamInvite, User, WhatsAppRole
from apps.core.aws import get_ses_client
from apps.tenancy.context import tenant_context
from tests.factories import OrganizationFactory, UserFactory


@pytest.mark.django_db
def test_team_management_1_to_1_supervisor_rules_and_ses_invite() -> None:
    org = OrganizationFactory(name="Equipo Demo SA")
    other_org = OrganizationFactory()
    admin_user = UserFactory()
    other_sup_user = UserFactory()

    with tenant_context(org.id):
        admin_m = Membership.objects.create(
            user=admin_user,
            organization=org,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
        )

    with tenant_context(other_org.id):
        other_sup_m = Membership.objects.create(
            user=other_sup_user,
            organization=other_org,
            portal_role=PortalRole.SUPERVISOR,
            whatsapp_role=WhatsAppRole.SUPERVISOR,
        )

    headers = {"HTTP_X_ORGANIZATION_ID": str(org.id)}
    client = APIClient()
    client.force_login(admin_user)

    # Create Supervisor
    r_sup = client.post(
        "/api/team/memberships/",
        data={
            "email": "sup@equipo.mx",
            "full_name": "Supervisor Uno",
            "phone_number": "521 81 1111-2222",
            "portal_role": PortalRole.SUPERVISOR,
            "whatsapp_role": WhatsAppRole.SUPERVISOR,
            "send_invite": True,
        },
        format="json",
        **headers,
    )
    assert r_sup.status_code == 201
    sup_id = r_sup.json()["id"]
    assert r_sup.json()["phone_number"] == "+528111112222"

    # Verify TeamInvite was issued & SES send_email worked against LocalStack
    with tenant_context(org.id):
        assert TeamInvite.objects.filter(user__email="sup@equipo.mx").exists()
    ses_stats = get_ses_client().get_send_statistics()
    assert "SendDataPoints" in ses_stats

    # Generator without supervisor fails 400
    r_no_sup = client.post(
        "/api/team/memberships/",
        data={
            "email": "gen@equipo.mx",
            "portal_role": PortalRole.GENERATOR,
            "whatsapp_role": WhatsAppRole.NONE,
        },
        format="json",
        **headers,
    )
    assert r_no_sup.status_code == 400
    assert "supervisor_membership" in r_no_sup.json()

    # Cross-org supervisor fails 400
    r_cross_sup = client.post(
        "/api/team/memberships/",
        data={
            "email": "gen@equipo.mx",
            "portal_role": PortalRole.GENERATOR,
            "whatsapp_role": WhatsAppRole.GENERATOR,
            "supervisor_membership": str(other_sup_m.id),
        },
        format="json",
        **headers,
    )
    assert r_cross_sup.status_code == 400

    # Invalid MX phone fails 400
    r_bad_phone = client.post(
        "/api/team/memberships/",
        data={
            "email": "gen@equipo.mx",
            "phone_number": "+15551234567",
            "portal_role": PortalRole.GENERATOR,
            "whatsapp_role": WhatsAppRole.GENERATOR,
            "supervisor_membership": sup_id,
        },
        format="json",
        **headers,
    )
    assert r_bad_phone.status_code == 400

    # Valid Generator linked to Supervisor succeeds
    r_gen = client.post(
        "/api/team/memberships/",
        data={
            "email": "gen@equipo.mx",
            "full_name": "Generador Uno",
            "phone_number": "55 2222 3333",
            "portal_role": PortalRole.GENERATOR,
            "whatsapp_role": WhatsAppRole.GENERATOR,
            "supervisor_membership": sup_id,
            "send_invite": False,
        },
        format="json",
        **headers,
    )
    assert r_gen.status_code == 201
    gen_id = r_gen.json()["id"]

    # Supervisor deactivation / demotion / deletion blocked while active Generator linked
    r_deact = client.patch(
        f"/api/team/memberships/{sup_id}/",
        data={"is_active": False},
        format="json",
        **headers,
    )
    assert r_deact.status_code == 400

    r_demote = client.patch(
        f"/api/team/memberships/{sup_id}/",
        data={"portal_role": PortalRole.VIEWER, "whatsapp_role": WhatsAppRole.NONE},
        format="json",
        **headers,
    )
    assert r_demote.status_code == 400

    r_del_sup = client.delete(f"/api/team/memberships/{sup_id}/", **headers)
    assert r_del_sup.status_code == 400

    # Reassign Generator to Admin, then deactivate Supervisor cleanly
    r_reassign = client.patch(
        f"/api/team/memberships/{gen_id}/",
        data={"supervisor_membership": str(admin_m.id)},
        format="json",
        **headers,
    )
    assert r_reassign.status_code == 200

    r_deact_ok = client.patch(
        f"/api/team/memberships/{sup_id}/",
        data={"is_active": False},
        format="json",
        **headers,
    )
    assert r_deact_ok.status_code == 200
    assert r_deact_ok.json()["is_active"] is False

    # Multi-org user linking: add other_sup_user to org without leaking other_org
    r_multi = client.post(
        "/api/team/memberships/",
        data={
            "email": other_sup_user.email,
            "portal_role": PortalRole.VIEWER,
            "whatsapp_role": WhatsAppRole.NONE,
            "send_invite": False,
        },
        format="json",
        **headers,
    )
    assert r_multi.status_code == 201

    # Supervisors endpoint lists active admins/supervisors only
    r_sups = client.get("/api/team/supervisors/", **headers)
    assert r_sups.status_code == 200
    assert [s["id"] for s in r_sups.json()] == [str(admin_m.id)]

    # Self-delete blocked; nonexistent membership -> 404
    assert client.delete(f"/api/team/memberships/{admin_m.id}/", **headers).status_code == 400
    assert client.patch(f"/api/team/memberships/{uuid.uuid4()}/", **headers).status_code == 404

    # Non-admin cannot mutate team
    gen_user = User.objects.get(email="gen@equipo.mx")
    gen_client = APIClient()
    gen_client.force_login(gen_user)
    assert gen_client.get("/api/team/memberships/", **headers).status_code == 403
    assert gen_client.get("/api/team/supervisors/", **headers).status_code == 200
