"""Tests for User, Organization, and DB-enforced 1-to-1 Supervisor Membership rules."""

from __future__ import annotations

import uuid

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.models import Membership, PortalRole, User, WhatsAppRole
from apps.tenancy.context import tenant_context
from tests.factories import OrganizationFactory, UserFactory


@pytest.mark.django_db
def test_user_uuidv4_argon2_email_lowercase_and_phone_normalization() -> None:
    user = User.objects.create_user(
        email="  Admin.User@Empresa.MX ",
        password="VeryStrongPassword!2026",
        phone_number="521 55 1234-5678",
    )
    user.full_clean()
    assert str(user) == "admin.user@empresa.mx"
    assert isinstance(user.id, uuid.UUID)
    assert user.id.version == 4
    assert user.email == "admin.user@empresa.mx"
    assert user.phone_number == "+525512345678"
    assert user.password.startswith("argon2$")
    assert user.check_password("VeryStrongPassword!2026")

    # Multiple users with NULL phone_number are allowed; empty string normalizes to None
    user2 = User.objects.create_user(
        email="second@empresa.mx",
        password="AnotherStrongPassword!2026",
        phone_number="",
    )
    assert user2.phone_number is None

    # Duplicate email (differing only by case) is blocked at DB layer
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(email="ADMIN.USER@empresa.mx", password="x")

    # Duplicate normalized phone number is blocked at DB layer
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user(
            email="third@empresa.mx",
            password="ThirdStrongPassword!2026",
            phone_number="+52 55 1234 5678",
        )


@pytest.mark.django_db
def test_organization_uuidv4_pk() -> None:
    org = OrganizationFactory()
    assert isinstance(org.id, uuid.UUID)
    assert org.id.version == 4


@pytest.mark.django_db
def test_membership_generator_requires_supervisor_in_db_and_clean() -> None:
    org = OrganizationFactory()
    gen_user = UserFactory()

    with tenant_context(org.id):
        # Portal GENERATOR without supervisor fails both clean() and DB CHECK
        m_portal = Membership(
            user=gen_user,
            organization=org,
            portal_role=PortalRole.GENERATOR,
            whatsapp_role=WhatsAppRole.NONE,
            supervisor_membership=None,
            is_active=True,
        )
        with pytest.raises(ValidationError):
            m_portal.full_clean()

        with pytest.raises(IntegrityError), transaction.atomic():
            m_portal.save()

        # WhatsApp GENERATOR without supervisor fails DB CHECK even if portal_role=NONE
        with pytest.raises(IntegrityError), transaction.atomic():
            Membership.objects.create(
                user=gen_user,
                organization=org,
                portal_role=PortalRole.NONE,
                whatsapp_role=WhatsAppRole.GENERATOR,
                supervisor_membership=None,
                is_active=True,
            )


@pytest.mark.django_db
def test_membership_no_self_supervision_and_no_cross_org_supervisor() -> None:
    org_a = OrganizationFactory()
    org_b = OrganizationFactory()
    user_a = UserFactory()
    user_b = UserFactory()

    with tenant_context(org_b.id):
        sup_b = Membership.objects.create(
            user=user_b,
            organization=org_b,
            portal_role=PortalRole.SUPERVISOR,
            whatsapp_role=WhatsAppRole.SUPERVISOR,
            is_active=True,
        )

    with tenant_context(org_a.id):
        # Cross-org supervisor rejected by clean() and composite FK
        gen_cross = Membership(
            user=user_a,
            organization=org_a,
            portal_role=PortalRole.GENERATOR,
            whatsapp_role=WhatsAppRole.GENERATOR,
            supervisor_membership=sup_b,
            is_active=True,
        )
        with pytest.raises(ValidationError):
            gen_cross.full_clean()

        with pytest.raises(IntegrityError), transaction.atomic():
            gen_cross.save()

        # Self-supervision rejected by clean() and CHECK
        sup_a = Membership.objects.create(
            user=user_a,
            organization=org_a,
            portal_role=PortalRole.SUPERVISOR,
            whatsapp_role=WhatsAppRole.NONE,
            is_active=True,
        )
        sup_a.supervisor_membership = sup_a
        with pytest.raises(ValidationError):
            sup_a.full_clean()

        with pytest.raises(IntegrityError), transaction.atomic():
            Membership.objects.filter(id=sup_a.id).update(supervisor_membership_id=sup_a.id)


@pytest.mark.django_db
def test_membership_supervisor_authority_and_deactivation_trigger() -> None:
    org = OrganizationFactory()
    sup_user = UserFactory()
    viewer_user = UserFactory()
    gen_user = UserFactory()

    with tenant_context(org.id):
        viewer = Membership.objects.create(
            user=viewer_user,
            organization=org,
            portal_role=PortalRole.VIEWER,
            whatsapp_role=WhatsAppRole.NONE,
            is_active=True,
        )
        # Linking generator to VIEWER fails clean() and trigger
        bad_gen = Membership(
            user=gen_user,
            organization=org,
            portal_role=PortalRole.GENERATOR,
            whatsapp_role=WhatsAppRole.NONE,
            supervisor_membership=viewer,
            is_active=True,
        )
        with pytest.raises(ValidationError):
            bad_gen.full_clean()

        with pytest.raises(IntegrityError), transaction.atomic():
            bad_gen.save()

        sup = Membership.objects.create(
            user=sup_user,
            organization=org,
            portal_role=PortalRole.SUPERVISOR,
            whatsapp_role=WhatsAppRole.NONE,
            is_active=True,
        )
        sup_backup = Membership.objects.create(
            user=UserFactory(),
            organization=org,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
            is_active=True,
        )
        gen = Membership.objects.create(
            user=gen_user,
            organization=org,
            portal_role=PortalRole.GENERATOR,
            whatsapp_role=WhatsAppRole.GENERATOR,
            supervisor_membership=sup,
            is_active=True,
        )
        gen.full_clean()
        assert str(gen) == f"{gen_user.id}@{org.id} (GENERATOR/GENERATOR)"

        # Updating a non-supervisor membership passes clean()
        viewer.portal_role = PortalRole.NONE
        viewer.full_clean()

        # Deactivating or demoting or deleting supervisor with active generator fails
        sup.is_active = False
        with pytest.raises(ValidationError):
            sup.full_clean()
        sup.refresh_from_db()

        with pytest.raises(IntegrityError), transaction.atomic():
            Membership.objects.filter(id=sup.id).update(is_active=False)

        with pytest.raises(IntegrityError), transaction.atomic():
            Membership.objects.filter(id=sup.id).update(portal_role=PortalRole.VIEWER)

        with pytest.raises(IntegrityError), transaction.atomic():
            Membership.objects.filter(id=sup.id).delete()

        # Reassigning generator to backup Admin allows deactivating original supervisor
        gen.supervisor_membership = sup_backup
        gen.save()

        sup.is_active = False
        sup.full_clean()
        sup.save()
        sup.refresh_from_db()
        assert sup.is_active is False


@pytest.mark.django_db
def test_superuser_creation_and_role_guards() -> None:
    admin = User.objects.create_superuser(
        email="SuperAdmin@FacturaTexto.mx",
        password="SuperSecretPassword!2026",
    )
    assert admin.is_staff is True
    assert admin.is_superuser is True
    assert admin.email == "superadmin@facturatexto.mx"

    with pytest.raises(ValueError, match="is_staff"):
        User.objects.create_superuser("bad1@facturatexto.mx", "Pass123456789!", is_staff=False)
    with pytest.raises(ValueError, match="is_superuser"):
        User.objects.create_superuser("bad2@facturatexto.mx", "Pass123456789!", is_superuser=False)
    with pytest.raises(ValueError, match="email"):
        User.objects.create_user("   ", "Pass123456789!")
