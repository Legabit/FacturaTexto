"""Enable and force PostgreSQL Row-Level Security on TeamInvite."""

from django.db import migrations

from apps.tenancy.rls import enable_tenant_rls


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_teaminvite"),
    ]

    operations = [
        enable_tenant_rls("accounts_teaminvite"),
    ]
