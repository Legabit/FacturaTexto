"""Add composite same-org supervisor FK, DB trigger rules, and dual-context RLS on Membership."""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE accounts_membership
                    ADD CONSTRAINT fk_membership_supervisor_same_org
                    FOREIGN KEY (supervisor_membership_id, organization_id)
                    REFERENCES accounts_membership (id, organization_id)
                    ON DELETE RESTRICT;

                CREATE OR REPLACE FUNCTION enforce_membership_supervisor_rules()
                RETURNS TRIGGER
                LANGUAGE plpgsql
                AS $$
                DECLARE
                    sup_active BOOLEAN;
                    sup_portal TEXT;
                    sup_wa TEXT;
                    has_active_generators BOOLEAN;
                    old_is_sup BOOLEAN;
                    new_is_sup BOOLEAN;
                BEGIN
                    IF TG_OP IN ('INSERT', 'UPDATE') THEN
                        IF NEW.supervisor_membership_id IS NOT NULL THEN
                            SELECT is_active, portal_role, whatsapp_role
                            INTO sup_active, sup_portal, sup_wa
                            FROM accounts_membership
                            WHERE id = NEW.supervisor_membership_id
                              AND organization_id = NEW.organization_id;

                            IF NOT FOUND
                               OR NOT sup_active
                               OR NOT (sup_portal IN ('ADMIN', 'SUPERVISOR') OR sup_wa = 'SUPERVISOR')
                            THEN
                                RAISE EXCEPTION
                                    'Assigned supervisor must be active and hold ADMIN or SUPERVISOR authority.'
                                    USING ERRCODE = '23514';
                            END IF;
                        END IF;
                    END IF;

                    IF TG_OP = 'UPDATE' THEN
                        old_is_sup := OLD.is_active AND (
                            OLD.portal_role IN ('ADMIN', 'SUPERVISOR')
                            OR OLD.whatsapp_role = 'SUPERVISOR'
                        );
                        new_is_sup := NEW.is_active AND (
                            NEW.portal_role IN ('ADMIN', 'SUPERVISOR')
                            OR NEW.whatsapp_role = 'SUPERVISOR'
                        );

                        IF old_is_sup AND (NOT new_is_sup OR NEW.organization_id <> OLD.organization_id) THEN
                            SELECT EXISTS (
                                SELECT 1
                                FROM accounts_membership
                                WHERE supervisor_membership_id = OLD.id
                                  AND is_active = TRUE
                                  AND (portal_role = 'GENERATOR' OR whatsapp_role = 'GENERATOR')
                            ) INTO has_active_generators;

                            IF has_active_generators THEN
                                RAISE EXCEPTION
                                    'Cannot deactivate or demote supervisor while active Generators remain linked.'
                                    USING ERRCODE = '23001';
                            END IF;
                        END IF;
                    END IF;

                    IF TG_OP = 'DELETE' THEN
                        SELECT EXISTS (
                            SELECT 1
                            FROM accounts_membership
                            WHERE supervisor_membership_id = OLD.id
                              AND is_active = TRUE
                              AND (portal_role = 'GENERATOR' OR whatsapp_role = 'GENERATOR')
                        ) INTO has_active_generators;

                        IF has_active_generators THEN
                            RAISE EXCEPTION
                                'Cannot delete supervisor while active Generators remain linked.'
                                USING ERRCODE = '23001';
                        END IF;
                        RETURN OLD;
                    END IF;

                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER trg_enforce_membership_supervisor_rules
                    BEFORE INSERT OR UPDATE OR DELETE ON accounts_membership
                    FOR EACH ROW
                    EXECUTE FUNCTION enforce_membership_supervisor_rules();

                ALTER TABLE accounts_membership ENABLE ROW LEVEL SECURITY;
                ALTER TABLE accounts_membership FORCE ROW LEVEL SECURITY;

                DROP POLICY IF EXISTS membership_select_policy ON accounts_membership;
                CREATE POLICY membership_select_policy ON accounts_membership
                    FOR SELECT
                    USING (
                        organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
                        OR user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    );

                DROP POLICY IF EXISTS membership_insert_policy ON accounts_membership;
                CREATE POLICY membership_insert_policy ON accounts_membership
                    FOR INSERT
                    WITH CHECK (
                        organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
                    );

                DROP POLICY IF EXISTS membership_update_policy ON accounts_membership;
                CREATE POLICY membership_update_policy ON accounts_membership
                    FOR UPDATE
                    USING (
                        organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
                    )
                    WITH CHECK (
                        organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
                    );

                DROP POLICY IF EXISTS membership_delete_policy ON accounts_membership;
                CREATE POLICY membership_delete_policy ON accounts_membership
                    FOR DELETE
                    USING (
                        organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
                    );
            """,
            reverse_sql="""
                DROP POLICY IF EXISTS membership_delete_policy ON accounts_membership;
                DROP POLICY IF EXISTS membership_update_policy ON accounts_membership;
                DROP POLICY IF EXISTS membership_insert_policy ON accounts_membership;
                DROP POLICY IF EXISTS membership_select_policy ON accounts_membership;
                ALTER TABLE accounts_membership NO FORCE ROW LEVEL SECURITY;
                ALTER TABLE accounts_membership DISABLE ROW LEVEL SECURITY;
                DROP TRIGGER IF EXISTS trg_enforce_membership_supervisor_rules ON accounts_membership;
                DROP FUNCTION IF EXISTS enforce_membership_supervisor_rules();
                ALTER TABLE accounts_membership DROP CONSTRAINT IF EXISTS fk_membership_supervisor_same_org;
            """,
        ),
    ]
