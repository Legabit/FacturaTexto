"""Factory Boy factories for Phase 0 models."""

from __future__ import annotations

import uuid

import factory

from apps.accounts.models import Membership, PortalRole, User, WhatsAppRole
from apps.organizations.models import Organization


class OrganizationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Organization

    name = factory.Sequence(lambda n: f"Empresa Demo {n} SA de CV")
    rfc = factory.Sequence(lambda n: f"EDE{n:06d}AA1")
    tax_regime = "601"
    postal_code = "06600"
    is_active = True


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    email = factory.Sequence(lambda n: f"user{n}@facturatexto.test")
    full_name = factory.Sequence(lambda n: f"Usuario Prueba {n}")
    phone_number = factory.Sequence(lambda n: f"+52551000{n:04d}")
    is_active = True

    @factory.post_generation
    def password(self, create: bool, extracted: str | None, **kwargs: object) -> None:
        raw_password = extracted or f"TestPass-{uuid.uuid4()}!"
        self.set_password(raw_password)
        if create:
            self.save(update_fields=["password"])


class MembershipFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Membership

    user = factory.SubFactory(UserFactory)
    organization = factory.SubFactory(OrganizationFactory)
    portal_role = PortalRole.VIEWER
    whatsapp_role = WhatsAppRole.NONE
    supervisor_membership = None
    is_active = True
