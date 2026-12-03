"""DRF ViewSets and views for Customers, ItemTemplates, Custom Catalogs & Invoice Fields."""

from __future__ import annotations

import uuid
from typing import Any

from django.db.models import Q, QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.permissions import IsOrgAdmin, IsOrgMember, get_request_org_id
from apps.catalogs.custom_fields import CustomFieldEngine, CustomFieldValidationError
from apps.catalogs.models import (
    Customer,
    InvoiceFieldDefinition,
    ItemTemplate,
    OrganizationCatalog,
    OrganizationCatalogEntry,
)
from apps.catalogs.serializers import (
    CustomerSerializer,
    CustomFieldPreviewRequestSerializer,
    CustomFieldPreviewResponseSerializer,
    InvoiceFieldDefinitionSerializer,
    ItemTemplateSerializer,
    OrganizationCatalogEntrySerializer,
    OrganizationCatalogSerializer,
)
from apps.organizations.models import Organization


class _TenantCatalogBaseViewSet(viewsets.ModelViewSet[Any]):
    """Shared org-scoped RBAC & serializer context helper."""

    def get_permissions(self) -> list[Any]:
        if self.action in {"list", "retrieve", "preview_validate"}:
            return [IsOrgMember()]
        return [IsOrgAdmin()]

    def _org_id(self) -> uuid.UUID:
        return get_request_org_id(self.request)

    def get_serializer_context(self) -> dict[str, Any]:
        ctx = dict(super().get_serializer_context())
        ctx["organization_id"] = self._org_id()
        return ctx

    def perform_create(self, serializer: serializers.BaseSerializer[Any]) -> None:
        serializer.save(organization_id=self._org_id())


class CustomerViewSet(_TenantCatalogBaseViewSet):
    """CRUD & parameterized search for frequent Customer records."""

    serializer_class = CustomerSerializer
    queryset = Customer.objects.none()

    def get_queryset(self) -> QuerySet[Customer]:
        if getattr(self, "swagger_fake_view", False):
            return Customer.objects.none()
        qs = Customer.objects.filter(organization_id=self._org_id())
        search = self.request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(legal_name__icontains=search)
                | Q(rfc__icontains=search)
                | Q(internal_code__icontains=search)
            )
        active_param = self.request.query_params.get("is_active")
        if active_param in {"true", "false"}:
            qs = qs.filter(is_active=(active_param == "true"))
        return qs


class ItemTemplateViewSet(_TenantCatalogBaseViewSet):
    """CRUD & parameterized search for editable ItemTemplate records."""

    serializer_class = ItemTemplateSerializer
    queryset = ItemTemplate.objects.none()

    def get_queryset(self) -> QuerySet[ItemTemplate]:
        if getattr(self, "swagger_fake_view", False):
            return ItemTemplate.objects.none()
        qs = ItemTemplate.objects.filter(organization_id=self._org_id())
        search = self.request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(description__icontains=search)
                | Q(sku__icontains=search)
                | Q(sat_product_key__icontains=search)
            )
        active_param = self.request.query_params.get("is_active")
        if active_param in {"true", "false"}:
            qs = qs.filter(is_active=(active_param == "true"))
        return qs


class OrganizationCatalogViewSet(_TenantCatalogBaseViewSet):
    """CRUD for company-defined reusable lookup catalogs."""

    serializer_class = OrganizationCatalogSerializer
    queryset = OrganizationCatalog.objects.none()

    def get_queryset(self) -> QuerySet[OrganizationCatalog]:
        if getattr(self, "swagger_fake_view", False):
            return OrganizationCatalog.objects.none()
        return OrganizationCatalog.objects.filter(organization_id=self._org_id())


class OrganizationCatalogEntryViewSet(_TenantCatalogBaseViewSet):
    """CRUD for entries within a tenant-owned OrganizationCatalog."""

    serializer_class = OrganizationCatalogEntrySerializer
    queryset = OrganizationCatalogEntry.objects.none()

    def _get_catalog(self) -> OrganizationCatalog:
        catalog_id = self.kwargs["catalog_id"]
        catalog = OrganizationCatalog.objects.filter(
            id=catalog_id,
            organization_id=self._org_id(),
        ).first()
        if catalog is None:
            raise NotFound("Catalog not found.")
        return catalog

    def get_serializer_context(self) -> dict[str, Any]:
        ctx = dict(super().get_serializer_context())
        if "catalog_id" in self.kwargs:
            ctx["catalog"] = self._get_catalog()
        return ctx

    def get_queryset(self) -> QuerySet[OrganizationCatalogEntry]:
        if getattr(self, "swagger_fake_view", False):
            return OrganizationCatalogEntry.objects.none()
        catalog = self._get_catalog()
        return OrganizationCatalogEntry.objects.filter(
            organization_id=self._org_id(),
            catalog=catalog,
        )

    def perform_create(self, serializer: serializers.BaseSerializer[Any]) -> None:
        catalog = self._get_catalog()
        serializer.save(organization_id=self._org_id(), catalog=catalog)


class InvoiceFieldDefinitionViewSet(_TenantCatalogBaseViewSet):
    """CRUD and dry-run validation preview for company-defined InvoiceFieldDefinitions."""

    serializer_class = InvoiceFieldDefinitionSerializer
    queryset = InvoiceFieldDefinition.objects.none()

    def get_queryset(self) -> QuerySet[InvoiceFieldDefinition]:
        if getattr(self, "swagger_fake_view", False):
            return InvoiceFieldDefinition.objects.none()
        return InvoiceFieldDefinition.objects.filter(organization_id=self._org_id())

    @extend_schema(
        request=CustomFieldPreviewRequestSerializer,
        responses={200: CustomFieldPreviewResponseSerializer},
        summary="Dry-run validate and resolve active custom fields",
    )
    @action(detail=False, methods=["post"], url_path="preview-validate")
    def preview_validate(self, request: Request) -> Response:
        req_ser = CustomFieldPreviewRequestSerializer(data=request.data)
        req_ser.is_valid(raise_exception=True)
        data = req_ser.validated_data

        org_id = self._org_id()
        org = Organization.objects.get(id=org_id)

        customer: Customer | None = None
        if data.get("customer_id"):
            customer = Customer.objects.filter(
                id=data["customer_id"], organization_id=org_id
            ).first()
            if customer is None:
                raise NotFound("Customer not found in active organization.")

        item_template: ItemTemplate | None = None
        if data.get("item_template_id"):
            item_template = ItemTemplate.objects.filter(
                id=data["item_template_id"], organization_id=org_id
            ).first()
            if item_template is None:
                raise NotFound("Item template not found in active organization.")

        definitions = list(
            InvoiceFieldDefinition.objects.filter(organization_id=org_id, is_active=True)
        )
        try:
            resolved = CustomFieldEngine.resolve_fields(
                definitions=definitions,
                raw_inputs=data["inputs"],
                organization=org,
                customer=customer,
                item_template=item_template,
            )
        except CustomFieldValidationError as exc:
            raise serializers.ValidationError({"inputs": str(exc)}) from exc

        return Response(
            {
                "resolved": [
                    {
                        "key": item.key,
                        "label": item.label,
                        "target_mapping": item.target_mapping,
                        "raw_value": item.raw_value,
                        "formatted_value": item.formatted_value,
                    }
                    for item in resolved.values()
                ]
            },
            status=status.HTTP_200_OK,
        )
