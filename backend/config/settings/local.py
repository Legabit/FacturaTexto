"""Local development settings."""

import os

from django.core.management.utils import get_random_secret_key

from .base import *  # noqa: F403
from .base import build_databases

DEBUG = True

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or get_random_secret_key()

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,backend").split(",")
    if host.strip()
]

SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

DATABASES = build_databases(default_name="facturatexto")
if not DATABASES["default"]["PASSWORD"]:
    DATABASES["default"]["PASSWORD"] = os.environ.get(
        "LOCAL_RUNTIME_DB_CRED", "facturatexto_runtime_local"
    )
if not DATABASES["migrator"]["PASSWORD"]:
    DATABASES["migrator"]["PASSWORD"] = os.environ.get(
        "LOCAL_MIGRATOR_DB_CRED", "facturatexto_migrator_local"
    )

AWS_ENDPOINT_URL = os.environ.get("AWS_ENDPOINT_URL") or "http://127.0.0.1:4566"
AWS_S3_PUBLIC_ENDPOINT_URL = os.environ.get("AWS_S3_PUBLIC_ENDPOINT_URL") or AWS_ENDPOINT_URL
AWS_ACCESS_KEY_ID = os.environ.get("AWS_ACCESS_KEY_ID") or "localstack-dev-key"
AWS_SECRET_ACCESS_KEY = os.environ.get("AWS_SECRET_ACCESS_KEY") or "localstack-dev-secret"
