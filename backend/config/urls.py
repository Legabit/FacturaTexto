"""Root URL configuration for FacturaTexto."""

from django.urls import path
from drf_spectacular.views import SpectacularAPIView

from apps.core.views import HealthCheckView

urlpatterns = [
    path("api/health/", HealthCheckView.as_view(), name="health-check"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
]
