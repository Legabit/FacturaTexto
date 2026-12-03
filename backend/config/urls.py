"""Root URL configuration for FacturaTexto."""

from django.conf import settings
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

from apps.core.admin import superuser_admin_site
from apps.core.views import HealthCheckView

urlpatterns = [
    path(settings.INTERNAL_ADMIN_PATH, superuser_admin_site.urls),
    path("api/health/", HealthCheckView.as_view(), name="health-check"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/auth/", include("apps.accounts.urls")),
    path("api/team/", include("apps.accounts.team_urls")),
    path("api/organization/", include("apps.organizations.urls")),
    path("api/", include("apps.catalogs.urls")),
]
