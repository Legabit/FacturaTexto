"""Core API views."""

import logging

from django.db import DatabaseError, connection
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.serializers import HealthResponseSerializer

logger = logging.getLogger(__name__)


class HealthCheckView(APIView):
    """Public health check verifying runtime PostgreSQL connectivity."""

    authentication_classes = ()
    permission_classes = (AllowAny,)

    @extend_schema(
        responses={
            200: HealthResponseSerializer,
            503: HealthResponseSerializer,
        },
        auth=[],
        summary="Service health check",
    )
    def get(self, request: Request) -> Response:
        db_ok = True
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                row = cursor.fetchone()
                db_ok = row is not None and row[0] == 1
        except DatabaseError as exc:
            logger.warning("Health check database error: %s", exc)
            db_ok = False

        payload = {
            "status": "ok" if db_ok else "degraded",
            "database": "ok" if db_ok else "error",
        }
        serializer = HealthResponseSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        http_status = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
        return Response(serializer.data, status=http_status)
