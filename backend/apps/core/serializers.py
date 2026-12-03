"""Serializers for core endpoints."""

from rest_framework import serializers


class HealthResponseSerializer(serializers.Serializer[dict[str, str]]):
    """Explicitly allowlisted health response payload."""

    status = serializers.ChoiceField(choices=["ok", "degraded"])
    database = serializers.ChoiceField(choices=["ok", "error"])
