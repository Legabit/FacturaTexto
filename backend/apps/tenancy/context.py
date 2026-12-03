"""Thread/async-safe tenant and user contextvars synchronized with PostgreSQL RLS GUCs."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal

from django.db import connection, transaction

_current_org_id: ContextVar[uuid.UUID | None] = ContextVar("current_org_id", default=None)
_current_user_id: ContextVar[uuid.UUID | None] = ContextVar("current_user_id", default=None)


def get_current_org_id() -> uuid.UUID | None:
    """Return the active organization UUID from contextvars, if set."""
    return _current_org_id.get()


def get_current_user_id() -> uuid.UUID | None:
    """Return the active user UUID from contextvars, if set."""
    return _current_user_id.get()


def _parse_uuid(value: uuid.UUID | str) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _set_db_guc(kind: Literal["org", "user"], value: str) -> None:
    """Execute a strictly parameterized transaction-local set_config call."""
    with connection.cursor() as cursor:
        if kind == "org":
            cursor.execute("SELECT set_config('app.current_org_id', %s, true)", [value])
        else:
            cursor.execute("SELECT set_config('app.current_user_id', %s, true)", [value])


@contextmanager
def tenant_context(org_id: uuid.UUID | str) -> Iterator[uuid.UUID]:
    """Bind app.current_org_id for the duration of an atomic transaction block."""
    parsed_org = _parse_uuid(org_id)
    previous = _current_org_id.get()
    token = _current_org_id.set(parsed_org)
    try:
        with transaction.atomic():
            _set_db_guc("org", str(parsed_org))
            try:
                yield parsed_org
            finally:
                if not connection.needs_rollback:
                    _set_db_guc("org", str(previous) if previous is not None else "")
    finally:
        _current_org_id.reset(token)


@contextmanager
def user_context(user_id: uuid.UUID | str) -> Iterator[uuid.UUID]:
    """Bind app.current_user_id for safe authentication / org-discovery Membership lookups."""
    parsed_user = _parse_uuid(user_id)
    previous = _current_user_id.get()
    token = _current_user_id.set(parsed_user)
    try:
        with transaction.atomic():
            _set_db_guc("user", str(parsed_user))
            try:
                yield parsed_user
            finally:
                if not connection.needs_rollback:
                    _set_db_guc("user", str(previous) if previous is not None else "")
    finally:
        _current_user_id.reset(token)
