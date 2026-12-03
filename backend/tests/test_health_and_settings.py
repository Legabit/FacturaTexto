"""Tests for /api/health/, fail-fast production settings, and log secret scrubbing."""

from __future__ import annotations

import importlib
import json
import logging
from unittest.mock import patch

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError
from rest_framework.test import APIClient

from apps.core.logging import JsonFormatter, SecretScrubbingFilter, scrub_mapping


@pytest.mark.django_db
def test_health_endpoint_ok() -> None:
    client = APIClient()
    response = client.get("/api/health/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.django_db
def test_health_endpoint_db_failure_returns_503() -> None:
    client = APIClient()
    with patch("apps.core.views.connection.cursor", side_effect=DatabaseError("db down")):
        response = client.get("/api/health/")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "error"}


def test_production_settings_fail_fast_on_missing_secret_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "app.facturatexto.com")
    import config.settings.base as base_settings

    importlib.reload(base_settings)
    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        import config.settings.production as prod_settings

        importlib.reload(prod_settings)


def test_production_settings_fail_fast_on_short_secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_SECRET_KEY", "too-short-secret")
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "app.facturatexto.com")
    import config.settings.base as base_settings

    importlib.reload(base_settings)
    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        import config.settings.production as prod_settings

        importlib.reload(prod_settings)


def test_production_settings_fail_fast_on_missing_allowed_hosts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DJANGO_SECRET_KEY", "x" * 64)
    monkeypatch.delenv("DJANGO_ALLOWED_HOSTS", raising=False)
    import config.settings.base as base_settings

    importlib.reload(base_settings)
    with pytest.raises(ImproperlyConfigured, match="DJANGO_ALLOWED_HOSTS"):
        import config.settings.production as prod_settings

        importlib.reload(prod_settings)


def test_production_settings_valid_enforces_hardening(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_SECRET_KEY", "s" * 64)
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "app.facturatexto.com")
    import sys

    import config.settings.base as base_settings

    sys.modules.pop("config.settings.production", None)
    importlib.reload(base_settings)
    import config.settings.production as prod_settings

    assert prod_settings.DEBUG is False
    assert prod_settings.SESSION_COOKIE_SECURE is True
    assert prod_settings.CSRF_COOKIE_SECURE is True
    assert prod_settings.SECURE_HSTS_SECONDS == 31536000
    sys.modules.pop("config.settings.production", None)
    importlib.reload(base_settings)


def test_secret_scrubbing_filter_and_json_formatter() -> None:
    payload = {
        "password": "my-csd-password",
        "nested": [{"api_key": "secret-123"}, {"org": "ok"}],
        "tuple_val": ("keep", {"token": "abc"}),
    }
    scrubbed = scrub_mapping(payload)
    assert scrubbed["password"] == "[REDACTED]"
    assert scrubbed["nested"][0]["api_key"] == "[REDACTED]"
    assert scrubbed["nested"][1]["org"] == "ok"
    assert scrubbed["tuple_val"][1]["token"] == "[REDACTED]"

    record = logging.LogRecord(
        name="facturatexto.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="Testing %(secret)s",
        args=({"secret": "should-not-leak"},),
        exc_info=None,
    )
    record.org_id = "11111111-1111-1111-1111-111111111111"
    record.extra_data = {"csd_key": "PRIVATE KEY BYTES", "safe": "ok"}

    flt = SecretScrubbingFilter()
    assert flt.filter(record) is True
    formatted = json.loads(JsonFormatter().format(record))
    assert formatted["message"] == "Testing [REDACTED]"
    assert formatted["org_id"] == "11111111-1111-1111-1111-111111111111"
    assert formatted["extra"]["csd_key"] == "[REDACTED]"
    assert formatted["extra"]["safe"] == "ok"
