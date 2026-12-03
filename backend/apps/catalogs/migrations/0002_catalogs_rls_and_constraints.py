"""Enable PostgreSQL RLS on all catalogs tables and add same-org composite FK."""

from django.db import migrations

from apps.tenancy.rls import enable_tenant_rls


class Migration(migrations.Migration):
    dependencies = [
        ("catalogs", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE catalogs_organizationcatalogentry
                    ADD CONSTRAINT fk_catalog_entry_same_org
                    FOREIGN KEY (catalog_id, organization_id)
                    REFERENCES catalogs_organizationcatalog (id, organization_id)
                    ON DELETE CASCADE;
            """,
            reverse_sql="""
                ALTER TABLE catalogs_organizationcatalogentry
                    DROP CONSTRAINT IF EXISTS fk_catalog_entry_same_org;
            """,
        ),
        enable_tenant_rls("catalogs_customer"),
        enable_tenant_rls("catalogs_itemtemplate"),
        enable_tenant_rls("catalogs_organizationcatalog"),
        enable_tenant_rls("catalogs_organizationcatalogentry"),
        enable_tenant_rls("catalogs_invoicefielddefinition"),
    ]
