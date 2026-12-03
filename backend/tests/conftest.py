"""Pytest configuration enforcing app_migrator migrations and app_runtime test execution."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from django.core.management import call_command
from django.db import connections
from pytest_django import DjangoDbBlocker


@pytest.fixture(scope="session")
def django_db_setup(django_db_blocker: DjangoDbBlocker) -> Iterator[None]:
    """Run all migrations using app_migrator while keeping runtime tests on app_runtime."""
    with django_db_blocker.unblock():
        call_command("migrate", "--database=migrator", "--noinput")
        # Ensure app_runtime connection does not hold stale catalog state
        connections["default"].close()
        yield
        connections.close_all()
