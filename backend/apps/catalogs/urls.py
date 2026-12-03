"""Catalogs & custom invoice fields URL routes."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.catalogs.views import (
    CustomerViewSet,
    InvoiceFieldDefinitionViewSet,
    ItemTemplateViewSet,
    OrganizationCatalogEntryViewSet,
    OrganizationCatalogViewSet,
)

router = DefaultRouter()
router.register("customers", CustomerViewSet, basename="customers")
router.register("item-templates", ItemTemplateViewSet, basename="item-templates")
router.register("custom-catalogs", OrganizationCatalogViewSet, basename="custom-catalogs")
router.register("invoice-fields", InvoiceFieldDefinitionViewSet, basename="invoice-fields")

entry_list = OrganizationCatalogEntryViewSet.as_view({"get": "list", "post": "create"})
entry_detail = OrganizationCatalogEntryViewSet.as_view(
    {"get": "retrieve", "patch": "partial_update", "delete": "destroy"}
)

urlpatterns = [
    path(
        "custom-catalogs/<uuid:catalog_id>/entries/",
        entry_list,
        name="custom-catalog-entries-list",
    ),
    path(
        "custom-catalogs/<uuid:catalog_id>/entries/<uuid:pk>/",
        entry_detail,
        name="custom-catalog-entries-detail",
    ),
    path("", include(router.urls)),
]
