# Phase 1 Implementation Plan: React Tenant Portal & DRF API — Auth, Team, Catalogs & Custom Invoice Fields

**Phase:** 1  
**Branch:** `feat/phase-1-portal-auth-catalogs-custom-fields`  
**Date:** 2026-12-03  
**Spec:** `specs/Phase-1-2026-12-03-portal-auth-catalogs-custom-fields/requirements.md`

---

## Task Group 1: Dependencies, S3/SES Client Helpers & Django Admin Lockdown

1. Add `google-re2`, `boto3` (plus `boto3-stubs[s3,ses]` / `types-boto3` dev stubs if needed for strict `mypy`), and `Pillow` (for image magic-byte / header validation on logo uploads) to `backend/pyproject.toml` and sync `uv.lock`.
2. Add AWS/LocalStack configuration to `config/settings/{base,local,test,production}.py`:
   - `AWS_ENDPOINT_URL`, `AWS_S3_FISCAL_BUCKET`, `AWS_SES_FROM_EMAIL`, `FRONTEND_APP_URL`, DRF `DEFAULT_THROTTLE_RATES` (`anon`, `auth_login`, `auth_register`).
   - Mount Django Admin at `/internal-admin/` using a custom `SuperuserAdminSite` restricting `has_permission(request)` strictly to `user.is_active and user.is_staff and user.is_superuser`.
3. Create `apps/core/aws.py` providing thin `boto3` S3/SES wrappers configured cleanly for LocalStack (`AWS_ENDPOINT_URL`) in dev/test and AWS IAM in production, plus `apps/core/validators.py` for Mexican SAT format validators (`validate_rfc`, `validate_postal_code`, `validate_sat_tax_regime`, `validate_sat_product_key`, `validate_sat_unit_key`, `validate_sat_payment_form`, `validate_sat_cfdi_use`).

---

## Task Group 2: Session Auth, Org Signup, Invite Token Flow & Org Switcher API

1. Add `TeamInvite` model in `apps/accounts/models.py` (storing `id`, `user`, `organization`, `token_hash` SHA-256, `expires_at`, `used_at`) inheriting `TenantScopedModel` with PostgreSQL RLS enabled & forced (`enable_tenant_rls("accounts_teaminvite")`).
2. Create DRF permissions in `apps/accounts/permissions.py` (`IsOrgMember`, `IsOrgAdmin`, `IsOrgAdminOrSupervisor`) reading `request.organization_id` (set by `TenantMiddleware`) and verifying active `Membership` role under `tenant_context`.
3. Implement auth serializers (explicit `fields` allowlists only) and views in `apps/accounts/views.py` + `urls.py`:
   - `GET /api/auth/csrf/`
   - `POST /api/auth/register/` (atomic `User` + `Organization` + `ADMIN` `Membership` creation inside `tenant_context(org.id)`, `login()` session cookie, throttled)
   - `POST /api/auth/login/` (email/password verification, session login, returns user + active memberships via `user_context`, throttled)
   - `POST /api/auth/logout/`
   - `GET /api/auth/me/` (returns user + active memberships)
   - `POST /api/auth/accept-invite/` (validates token hash + expiry, sets Argon2 password via `validate_password`, marks `used_at`)
4. Write auth & admin isolation tests (`test_auth_and_admin.py`): signup atomicity, CSRF enforcement, invalid credentials/throttling, `me` excludes secrets, invite acceptance & replay rejection, and `/internal-admin/` denying non-superuser tenant admins.

---

## Task Group 3: Organization Fiscal Profile, S3 Logo Upload & Team/Whitelist API

1. Implement Organization Fiscal Profile endpoints in `apps/organizations/`:
   - `GET / PATCH /api/organization/` (`OrganizationProfileSerializer` with explicit `fields`, validating RFC, postal code, tax regime, emails; `PATCH` restricted to `IsOrgAdmin`).
   - `POST /api/organization/logo/` validating `<= 2 MB` size and genuine PNG/JPEG/WebP image bytes via `Pillow` (blocking SVG/HTML/corrupt uploads), storing under `tenants/{org_id}/assets/logo.{ext}` in S3, and returning 60-second presigned URL.
   - `GET /api/organization/logo-url/` returning 60-second presigned URL after RLS/membership check.
2. Implement Team & Whitelist endpoints in `apps/accounts/`:
   - `GET / POST /api/team/memberships/`, `PATCH / DELETE /api/team/memberships/{id}/`, `GET /api/team/supervisors/`.
   - Handle creating/linking users by email/phone (`normalize_mx_phone`), enforcing 1-to-1 `supervisor_membership` for active Generators, surfacing clean 400 validation errors on supervisor deactivation/demotion while Generators remain linked, and optionally dispatching invite email via LocalStack SES.
3. Write unit + LocalStack integration tests (`test_organization_profile.py`, `test_team_management.py`): cross-tenant `X-Organization-ID` spoofing -> 403, role restrictions (`VIEWER`/`GENERATOR` cannot patch org or team), SVG/oversized logo rejection, real LocalStack S3 upload + presigned GET, and SES invite email capture.

---

## Task Group 4: `Customer`, `ItemTemplate` & `TaxCalculatorService`

1. Create `apps/catalogs/` with `Customer` and `ItemTemplate` models (both inheriting `TenantScopedModel` with `enable_tenant_rls` migrations):
   - `Customer`: `rfc`, `legal_name`, `tax_regime`, `postal_code`, `email`, `internal_code`, `default_payment_form`, `default_cfdi_use`, `credit_days`, `extra_attributes` JSONB (depth/size/key validated), `is_active`.
   - `ItemTemplate`: `name`, `description`, `sku`, `sat_product_key`, `sat_unit_key`, `default_unit_price`, `tax_config` JSONB (schema-validated IVA, RESICO 1.25% ISR retention, IEPS percent/fixed), `is_active`.
2. Implement `TaxCalculatorService` (`apps/catalogs/tax.py`) using exact `Decimal` math (`ROUND_HALF_UP`) supporting IVA (16%, 8%, 0%, exempt), RESICO 1.25% ISR retention, and IEPS (percentage or fixed per unit), plus invoice total aggregation.
3. Build DRF ViewSets/serializers (`/api/customers/`, `/api/item-templates/`) with explicit `fields`, parameterized ORM search (`?search=`, `?is_active=`), and `IsOrgMember` (read) / `IsOrgAdmin` (write).
4. Write CRUD, SQLi negative, IDOR negative, and `Hypothesis` (`>= 1,000` examples) tax-math fuzz tests (`test_customers_and_templates.py`, `test_tax_calculator.py`).

---

## Task Group 5: Company-Defined Invoice Fields, Custom Catalogs & `CustomFieldEngine`

1. Add `OrganizationCatalog`, `OrganizationCatalogEntry`, and `InvoiceFieldDefinition` models in `apps/catalogs/` (all inheriting `TenantScopedModel` + `enable_tenant_rls` migrations; `OrganizationCatalogEntry` also enforces same-org `catalog` validation).
2. Implement `CustomFieldEngine` (`apps/catalogs/custom_fields.py`):
   - `DB_ENTITY_FIELD`: strict server-side allowlist of safe field paths + `allow_user_override`, rejecting arbitrary ORM traversal (`__`, `created_by__password`, `organization__provider_org_id`, etc.) at both definition time and runtime.
   - `DB_CATALOG_SELECT`: same-org `catalog_id` verification and entry code validation.
   - `OPEN_FIELD` (`TEXT | NUMBER | DATE | EMAIL`): length/range/format checks + safe presets or `google-re2` linear-time regex compilation (rejecting unsafe/backtracking/oversized patterns).
   - `FIXED_DEFAULT`: static scalar resolution.
   - Output mapping & escaping: mandatory `django.utils.html.escape()` and HTML/SSRF tag / control-char defense on `PDF_CUSTOM_SECTION` and `EMAIL_METADATA` targets.
3. Build DRF endpoints (`/api/custom-catalogs/`, `/api/custom-catalogs/{id}/entries/`, `/api/invoice-fields/`, `/api/invoice-fields/preview-validate/`).
4. Write comprehensive security & `Hypothesis` fuzz tests (`test_custom_fields_security.py`):
   - Cross-tenant catalog UUID IDOR attempts.
   - Disallowed `DB_ENTITY_FIELD` path traversal attempts (`created_by__password`, `user__password`, `organization__provider_org_id`).
   - Malicious ReDoS pattern rejection (`(a+)+$`) + `google-re2` linear execution check.
   - `Hypothesis` (`>= 1,000` examples) open-field HTML/SSRF/SQLi/Unicode/control-char fuzzing proving zero unescaped `<script>`, `<iframe>`, `<img>`, or unhandled errors.

---

## Task Group 6: OpenAPI Contract Sync & React Tenant Portal UI

1. Export updated OpenAPI 3 schema (`backend/schema.yaml`) via `manage.py spectacular --validate --fail-on-warn` and regenerate `frontend/src/api/schema.d.ts` via `pnpm generate:api`.
2. Build typed API client & auth/org state in `frontend/src/`:
   - CSRF token helper, `X-Organization-ID` header injection from active org state, 401/403 handling, TanStack Query cache reset on org switch.
   - `AuthProvider`, `ProtectedRoute`, and responsive Portal Shell with Org Switcher and navigation sidebar.
3. Implement React Portal pages & forms:
   - Auth pages: `LoginPage`, `RegisterOrgPage`, `AcceptInvitePage`.
   - `FiscalProfilePage` (fiscal details form + PNG/JPEG/WebP logo upload & presigned preview).
   - `TeamManagementPage` (whitelist table, add/edit member modal, independent portal/WhatsApp roles, 1-to-1 supervisor selector, linked-generator error feedback).
   - `CustomersPage` (search, active filter, CRUD form including custom attributes).
   - `ItemTemplatesPage` (CRUD form with SAT keys & IVA/RESICO/IEPS tax config).
   - `CustomFieldsPage` (Custom Catalogs + Entries manager, and `InvoiceFieldDefinition` Builder UI with dynamic `source_type` config, `target_mapping`, `display_order`, and live preview).
4. Write `Vitest` + React Testing Library + `MSW` tests covering auth guard, org switcher isolation, fiscal/logo upload, team 1-to-1 supervisor rules, customer/template CRUD, and custom catalog & field builder (`>= 85%` coverage on critical workflows).

---

## Task Group 7: Full Phase 1 Verification & DevSecOps Gates

1. Run complete backend test suite against PostgreSQL 17 (`app_runtime` role) + LocalStack (S3/SES):
   - Verify `>= 90%` overall coverage and **100%** coverage on `apps/tenancy/`, `apps/core/phone.py`, `apps/catalogs/tax.py`, `apps/catalogs/custom_fields.py`, and `Membership`/IDOR security modules.
2. Run negative IDOR & SQLi suite across all Phase 1 endpoints (tampered `X-Organization-ID`, cross-tenant UUIDs, SQLi search/filter payloads, disallowed `DB_ENTITY_FIELD` paths).
3. Run all linters, typecheckers, contract checks, and security scanners:
   - `ruff check`, `ruff format --check`, `mypy`, `Bandit`, `Semgrep` (OWASP + custom SQL/RLS/React rules), `pip-audit`, `pnpm lint`, `pnpm typecheck`, `pnpm test`, `pnpm build`, `pnpm audit`, `gitleaks`, `Checkov`.
4. Verify Docker Compose full stack builds and passes health/smoke checks cleanly.
