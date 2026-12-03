"""PostgreSQL Row-Level Security (RLS) & role separation proof suite."""

from __future__ import annotations

import pytest
from django.db import ProgrammingError, connection, transaction
from pytest_django import DjangoDbBlocker

from apps.accounts.models import Membership, PortalRole, WhatsAppRole
from apps.organizations.models import Organization
from apps.tenancy.context import (
    get_current_org_id,
    get_current_user_id,
    tenant_context,
    user_context,
)
from apps.tenancy.models import RLSTestRecord
from apps.tenancy.rls import enable_tenant_rls
from tests.factories import OrganizationFactory, UserFactory


@pytest.mark.django_db
def test_runtime_role_cannot_execute_ddl_or_escalate() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_user")
        row = cursor.fetchone()
        assert row is not None
        assert row[0] == "app_runtime"

    with pytest.raises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("ALTER TABLE tenancy_rlstestrecord ADD COLUMN hack text")

    with pytest.raises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DROP TABLE tenancy_rlstestrecord")

    with pytest.raises(ProgrammingError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SET ROLE app_migrator")


@pytest.mark.django_db
def test_rls_blocks_unscoped_reads_and_writes_without_context() -> None:
    org = OrganizationFactory()
    with tenant_context(org.id):
        RLSTestRecord.objects.create(organization=org, label="org-secret")

    # Outside tenant_context, unscoped QuerySet returns 0 rows (fail-closed)
    assert get_current_org_id() is None
    assert RLSTestRecord.objects.count() == 0

    # Outside tenant_context, INSERT is rejected by PostgreSQL RLS
    with pytest.raises(ProgrammingError), transaction.atomic():
        RLSTestRecord.objects.create(organization=org, label="unauthorized-insert")


@pytest.mark.django_db
def test_rls_cross_tenant_read_and_write_isolation() -> None:
    org_a = OrganizationFactory(name="Org A")
    org_b = OrganizationFactory(name="Org B")

    with tenant_context(org_a.id):
        rec_a = RLSTestRecord.objects.create(organization=org_a, label="alpha")

    with tenant_context(org_b.id):
        rec_b = RLSTestRecord.objects.create(organization=org_b, label="beta")

    # Intentionally omit .filter(organization=...) — RLS alone must isolate rows
    with tenant_context(org_a.id):
        visible_ids = list(RLSTestRecord.objects.values_list("id", flat=True))
        assert visible_ids == [rec_a.id]
        assert str(rec_a) == f"alpha ({org_a.id})"
        assert rec_b.id not in visible_ids

        # Cross-tenant INSERT blocked by WITH CHECK policy
        with pytest.raises(ProgrammingError), transaction.atomic():
            RLSTestRecord.objects.create(organization=org_b, label="forged-b")

        # Cross-tenant UPDATE/DELETE affect 0 rows at PostgreSQL layer
        updated = RLSTestRecord.objects.filter(id=rec_b.id).update(label="tampered")
        deleted, _ = RLSTestRecord.objects.filter(id=rec_b.id).delete()
        assert updated == 0
        assert deleted == 0

    # Confirm Org B record remains intact
    with tenant_context(org_b.id):
        rec_b.refresh_from_db()
        assert rec_b.label == "beta"


@pytest.mark.django_db
def test_membership_dual_context_rls_and_write_protection() -> None:
    org_a = OrganizationFactory()
    org_b = OrganizationFactory()
    user_1 = UserFactory()
    user_2 = UserFactory()

    with tenant_context(org_a.id):
        m1_a = Membership.objects.create(
            user=user_1,
            organization=org_a,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
        )
        m2_a = Membership.objects.create(
            user=user_2,
            organization=org_a,
            portal_role=PortalRole.VIEWER,
            whatsapp_role=WhatsAppRole.NONE,
        )

    with tenant_context(org_b.id):
        m1_b = Membership.objects.create(
            user=user_1,
            organization=org_b,
            portal_role=PortalRole.SUPERVISOR,
            whatsapp_role=WhatsAppRole.SUPERVISOR,
        )

    # Under user_context(user_1.id), user_1 sees own memberships across orgs, NOT user_2
    with user_context(user_1.id):
        assert get_current_user_id() == user_1.id
        ids = set(Membership.objects.values_list("id", flat=True))
        assert ids == {m1_a.id, m1_b.id}
        assert m2_a.id not in ids

        # user_context alone does NOT allow INSERT/UPDATE/DELETE on Membership
        with pytest.raises(ProgrammingError), transaction.atomic():
            Membership.objects.create(
                user=user_1,
                organization=org_b,
                portal_role=PortalRole.ADMIN,
                whatsapp_role=WhatsAppRole.NONE,
            )

        assert Membership.objects.filter(id=m1_a.id).update(portal_role=PortalRole.VIEWER) == 0
        deleted, _ = Membership.objects.filter(id=m1_a.id).delete()
        assert deleted == 0

    # Under tenant_context(org_a.id), cannot see or mutate org_b memberships
    with tenant_context(org_a.id):
        assert set(Membership.objects.values_list("id", flat=True)) == {m1_a.id, m2_a.id}
        with pytest.raises(ProgrammingError), transaction.atomic():
            Membership.objects.create(
                user=user_2,
                organization=org_b,
                portal_role=PortalRole.ADMIN,
                whatsapp_role=WhatsAppRole.NONE,
            )


def test_guc_resets_across_committed_transactions(django_db_blocker: DjangoDbBlocker) -> None:
    """Verify transaction-local set_config resets cleanly across real commits."""
    with django_db_blocker.unblock():
        org = Organization.objects.create(name="Committed Org")
        try:
            with tenant_context(org.id):
                RLSTestRecord.objects.create(organization=org, label="committed-row")

            assert get_current_org_id() is None
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_setting('app.current_org_id', true)")
                row = cursor.fetchone()
                assert row is not None
                assert row[0] in ("", None)

            assert RLSTestRecord.objects.count() == 0
        finally:
            with tenant_context(org.id):
                RLSTestRecord.objects.filter(organization=org).delete()
            org.delete()


def test_rls_helper_rejects_unsafe_table_identifier() -> None:
    with pytest.raises(ValueError, match="Invalid SQL table identifier"):
        enable_tenant_rls("bad_table; DROP TABLE users;--")


@pytest.mark.django_db
def test_contexts_skip_guc_reset_when_connection_needs_rollback() -> None:
    org = OrganizationFactory()
    user = UserFactory()

    with pytest.raises(ProgrammingError), tenant_context(org.id):
        RLSTestRecord.objects.create(organization=OrganizationFactory(), label="fail")

    with pytest.raises(ProgrammingError), user_context(user.id):
        Membership.objects.create(user=user, organization=org)

    assert get_current_org_id() is None
    assert get_current_user_id() is None
