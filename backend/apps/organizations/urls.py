"""Organization fiscal profile URL routes."""

from django.urls import path

from apps.organizations.views import OrganizationLogoUploadView, OrganizationProfileView

urlpatterns = [
    path("", OrganizationProfileView.as_view(), name="organization-profile"),
    path("logo/", OrganizationLogoUploadView.as_view(), name="organization-logo-upload"),
]
