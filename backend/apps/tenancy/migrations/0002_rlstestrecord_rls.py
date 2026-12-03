"""Enable and force PostgreSQL Row-Level Security on RLSTestRecord."""

from django.db import migrations

from apps.tenancy.rls import enable_tenant_rls


class Migration(migrations.Migration):
    dependencies = [
        ("tenancy", "0001_initial"),
    ]

    operations = [
        enable_tenant_rls("tenancy_rlstestrecord"),
    ]
