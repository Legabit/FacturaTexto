"""Reusable PostgreSQL Row-Level Security (RLS) migration helpers."""

import re

from django.db import migrations

_TABLE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def enable_tenant_rls(table_name: str) -> migrations.RunSQL:
    """Return a RunSQL migration enabling & forcing standard org-scoped RLS on a table."""
    if not _TABLE_NAME_RE.match(table_name):
        raise ValueError(f"Invalid SQL table identifier: {table_name!r}")

    forward_sql = f"""
        ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON {table_name};
        CREATE POLICY tenant_isolation ON {table_name}
            USING (
                organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            )
            WITH CHECK (
                organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            );
    """
    reverse_sql = f"""
        DROP POLICY IF EXISTS tenant_isolation ON {table_name};
        ALTER TABLE {table_name} NO FORCE ROW LEVEL SECURITY;
        ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY;
    """
    return migrations.RunSQL(sql=forward_sql, reverse_sql=reverse_sql)
