"""Test suite settings."""

import os

from django.core.management.utils import get_random_secret_key

from .base import *  # noqa: F403
from .base import build_databases

DEBUG = False

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or get_random_secret_key()

ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]

SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

DATABASES = build_databases(default_name="facturatexto_test")
if not DATABASES["default"]["PASSWORD"]:
    DATABASES["default"]["PASSWORD"] = os.environ.get(
        "TEST_RUNTIME_DB_CRED", "facturatexto_runtime_local"
    )
if not DATABASES["migrator"]["PASSWORD"]:
    DATABASES["migrator"]["PASSWORD"] = os.environ.get(
        "TEST_MIGRATOR_DB_CRED", "facturatexto_migrator_local"
    )
# Use single-database test mirror avoidance; pytest fixture manages migrations via migrator.
DATABASES["default"]["TEST"] = {"NAME": DATABASES["default"]["NAME"]}
DATABASES["migrator"]["TEST"] = {"MIRROR": "default"}
