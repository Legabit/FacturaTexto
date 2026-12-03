# Phase 0 Implementation Plan: Repository Bootstrap, Multi-Tenant RLS & CI Security Gates

**Phase:** 0  
**Branch:** `feat/phase-0-repo-bootstrap-rls-ci`  
**Date:** 2026-12-03  
**Spec:** `specs/Phase-0-2026-12-03-repo-bootstrap-rls-ci/requirements.md`

---

## Task Group 1: Monorepo Scaffold, Docker Compose & PostgreSQL Role Separation

1. Create root repository configuration: `.gitignore`, `.editorconfig`, `.gitleaks.toml`, `.pre-commit-config.yaml`, and `Makefile` (common dev/test/lint/schema targets).
2. Author PostgreSQL 17 initialization script (`docker/postgres/init-roles.sql`) creating:
   - `app_migrator` role (schema owner, migration execution).
   - `app_runtime` role (`NOSUPERUSER`, `NOBYPASSRLS`, no DDL; `CONNECT` on DB, `USAGE` on schema, default `SELECT, INSERT, UPDATE, DELETE` privileges on tables owned by `app_migrator`).
   - Test database role setup matching production privilege boundaries.
3. Create `docker-compose.yml` with PostgreSQL 17 (mounting `init-roles.sql`, healthcheck), LocalStack (`SERVICES=s3,sqs,ses`, healthcheck), `backend` (non-root `python:3.12-slim` multi-stage `backend/Dockerfile`), and `frontend` (non-root `frontend/Dockerfile`).
4. Verify Dockerfiles and Compose satisfy Checkov baseline checks (non-root `USER`, explicit image tags, healthchecks, no hardcoded secrets).

---

## Task Group 2: Backend Django 5.2 LTS / DRF Bootstrap & Hardened Settings

1. Initialize `backend/` with `uv` (`pyproject.toml`, `uv.lock`) pinning Python `>=3.12`, Django 5.2 LTS, DRF, `drf-spectacular`, `psycopg[binary]`, `argon2-cffi`, and dev dependencies (`ruff`, `mypy`, `django-stubs`, `djangorestframework-stubs`, `pytest`, `pytest-django`, `pytest-cov`, `Hypothesis`, `factory_boy`, `bandit`, `pip-audit`).
2. Configure `ruff` (lint + format) and strict `mypy` (`mypy_django_plugin`, `mypy_drf_plugin`) in `backend/pyproject.toml`.
3. Create Django project `config/` with split settings (`base.py`, `local.py`, `test.py`, `production.py`):
   - `DEBUG = False` default; fail-fast validation on `DJANGO_SECRET_KEY` (length >= 50 in prod) and `DJANGO_ALLOWED_HOSTS`.
   - `PASSWORD_HASHERS = ["django.contrib.auth.hashers.Argon2PasswordHasher", ...]`.
   - Hardened cookie/CSRF/security headers (`SESSION_COOKIE_HTTPONLY`, `CSRF_COOKIE_HTTPONLY`, `SameSite=Lax`, `X_FRAME_OPTIONS = "DENY"`, `SECURE_CONTENT_TYPE_NOSNIFF`, `SECURE_REFERRER_POLICY`, production HSTS/SSL).
   - Separate database configuration support for `MIGRATOR` (`app_migrator`) vs. default runtime (`app_runtime`) connections.
   - `drf-spectacular` OpenAPI 3 settings.
4. Implement `/api/health/` DRF endpoint (`apps/core/`) with explicit serializer field allowlist (`HealthResponseSerializer`) checking DB connectivity via safe ORM/parameterized check.
5. Configure structured JSON logging baseline with secret-scrubbing filter scaffolding.

---

## Task Group 3: Canonical Mexican Phone Number Normalizer

1. Implement `normalize_mx_phone(raw: str) -> str` and `InvalidPhoneNumberError` in `backend/apps/core/phone.py` (with Django validator helper `validate_mx_phone`):
   - Strip formatting punctuation (` `, `-`, `.`, `(`, `)`) and leading/trailing whitespace.
   - Reject non-ASCII digits, control characters, oversized inputs (> 64 chars), non-numeric characters, or invalid country codes.
   - Normalize 10-digit national, `52` / `+52` / `0052`, and `521` / `+521` / `00521` inputs strictly to `+52XXXXXXXXXX`.
2. Write comprehensive unit tests and `Hypothesis` property/fuzz test suite (`>= 1,000` examples per property) covering format variants, idempotency, strict regex output invariant `^\+52[0-9]{10}$`, and adversarial Unicode/SQLi/control-char inputs with 100% branch coverage.

---

## Task Group 4: Core Identity Models & DB-Enforced 1-to-1 Supervisor Constraints

1. Create `apps/organizations/` with `Organization` model (UUIDv4 PK, `name`, `rfc`, `tax_regime`, `postal_code`, `provider_org_id`, `csd_serial`, `csd_valid_until`, `manifest_signed_at`, `reply_to_email`, `cc_email`, `logo_s3_key`, `billing_status`, `is_active`, timestamps).
2. Create `apps/accounts/` with custom `User` model (`AUTH_USER_MODEL = "accounts.User"`, UUIDv4 PK, lowercase unique `email` as `USERNAME_FIELD`, unique nullable E.164 `phone_number` auto-normalized via `normalize_mx_phone`, `full_name`, `is_active`, `is_staff`, `is_superuser`, `totp_secret`, Argon2 password hashing) and custom `UserManager`.
3. Implement `Membership` model in `apps/accounts/` with:
   - UUIDv4 PK, `user` FK, `organization` FK, `portal_role` (`ADMIN | SUPERVISOR | GENERATOR | VIEWER | NONE`), `whatsapp_role` (`SUPERVISOR | GENERATOR | NONE`), `supervisor_membership` nullable self-FK, `is_active`.
   - `UniqueConstraint(fields=["user", "organization"])` and `UniqueConstraint(fields=["id", "organization"])`.
   - `CheckConstraint` enforcing `supervisor_membership IS NOT NULL` when `is_active=True` and (`portal_role="GENERATOR"` or `whatsapp_role="GENERATOR"`), and `CheckConstraint` blocking self-supervision (`supervisor_membership != id`).
   - Django `clean()` validation mirroring all DB rules.
4. Add custom SQL migration (executed under `app_migrator`) adding:
   - Composite foreign key `(supervisor_membership_id, organization_id)` -> `accounts_membership(id, organization_id)`.
   - PostgreSQL trigger function enforcing:
     - Referenced `supervisor_membership` must be active and hold `portal_role IN ('ADMIN', 'SUPERVISOR')` or `whatsapp_role = 'SUPERVISOR'`.
     - Active supervisor cannot be deactivated, demoted out of supervisor authority, or deleted while any active Generator `Membership` still references it.
5. Add `factory_boy` factories and exhaustive unit/DB-constraint tests (testing both Django validation and raw ORM `bulk_create`/`update` bypasses hitting PostgreSQL constraints/triggers).

---

## Task Group 5: Multi-Tenant Context Engine & PostgreSQL Row-Level Security (RLS)

1. Create `apps/tenancy/` containing:
   - `contextvars.ContextVar` definitions for `current_org_id` and `current_user_id`.
   - `tenant_context(org_id)` and `user_context(user_id)` context managers wrapping `transaction.atomic()` and setting GUCs strictly via parameterized `SELECT set_config('app.current_org_id', %s, true)` / `SELECT set_config('app.current_user_id', %s, true)`.
   - `TenantScopedModel` abstract base model (`id` UUIDv4 PK, `organization` FK, timestamps).
   - Reusable migration helper for applying `ENABLE ROW LEVEL SECURITY`, `FORCE ROW LEVEL SECURITY`, and standard `tenant_isolation` policies.
   - Concrete `RLSTestRecord(TenantScopedModel)` model for automated RLS verification.
   - `TenantMiddleware` reading `X-Organization-ID`, validating UUID + active `Membership` for authenticated requests, rejecting unauthorized/tampered org headers with `403`, and binding `tenant_context`.
2. Add PostgreSQL RLS migrations (run under `app_migrator`, granting `app_runtime` DML privileges):
   - `RLSTestRecord`: `ENABLE` + `FORCE` RLS with `USING` and `WITH CHECK` strictly matching `organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid`.
   - `Membership`: `ENABLE` + `FORCE` RLS with:
     - `SELECT` policy allowing `organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid` OR `user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid`.
     - `INSERT` / `UPDATE` / `DELETE` policies strictly requiring `organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid` (blocking cross-tenant or self-escalation mutations).
3. Configure `pytest` database fixtures so migrations execute as `app_migrator` while tests run queries over the RLS-restricted `app_runtime` role.
4. Write automated negative RLS test suite proving:
   - Unscoped `RLSTestRecord.objects.all()` under Org A context returns zero Org B records.
   - Unscoped queries with no tenant context return zero rows and fail on `INSERT`/`UPDATE`/`DELETE`.
   - Cross-tenant `INSERT`, `UPDATE`, and `DELETE` fail at PostgreSQL RLS layer even when bypassing Django filters.
   - `Membership` `user_context` allows reading own org memberships while blocking reads of other users' memberships and blocking all writes without matching `org_id`.
   - `app_runtime` role itself fails `ALTER TABLE` / `DROP TABLE` / `SET ROLE app_migrator` attempts.

---

## Task Group 6: Frontend React / TypeScript / Vite Bootstrap & OpenAPI Contract Sync

1. Initialize `frontend/` with `pnpm` (`package.json`, `pnpm-lock.yaml`): React 19, TypeScript (strict), Vite, Tailwind CSS, TanStack Query, React Router, `openapi-typescript`, `Vitest`, React Testing Library, `@testing-library/jest-dom`, `MSW`, ESLint.
2. Configure ESLint rule explicitly disallowing `dangerouslySetInnerHTML` (`react/no-danger: "error"`).
3. Export backend OpenAPI schema (`backend/schema.yaml` via `manage.py spectacular --validate --fail-on-warn`) and generate `frontend/src/api/schema.d.ts` via `openapi-typescript` with typed API client helper.
4. Build minimal SPA shell (`App.tsx`, router, `QueryClientProvider`, health status indicator calling `/api/health/`).
5. Write `Vitest` + `MSW` smoke tests verifying `/api/health/` rendering, loading/error states, and zero console errors.

---

## Task Group 7: DevSecOps CI Pipeline & Custom Semgrep Security Rules

1. Author custom Semgrep rules (`.semgrep/facturatexto-security.yml`) banning:
   - Django `.extra()` and `RawSQL`.
   - Non-literal / f-string / `%`-formatted / `+`-concatenated SQL in `cursor.execute(...)`.
   - DRF `fields = "__all__"`.
   - Python `subprocess.*`, `eval()`, `exec()`.
   - React `dangerouslySetInnerHTML`.
2. Create `.github/workflows/ci.yml` running on every push/PR:
   - **Secret Scan:** `gitleaks`.
   - **SAST:** `Bandit` (`backend/`) + `Semgrep` (OWASP Python/TypeScript + `.semgrep/facturatexto-security.yml`).
   - **SCA:** `pip-audit` + `pnpm audit --audit-level=high`.
   - **IaC / Container Scan:** `Checkov` across `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, and `.github/workflows/`.
   - **Backend Quality & Tests:** `ruff check`, `ruff format --check`, `mypy`, OpenAPI export + validation, `pytest` with coverage gates (`>= 90%` overall, `100%` on RLS, tenancy, phone normalizer, and Membership constraints) against a live PostgreSQL 17 service configured with `app_migrator` and `app_runtime`.
   - **Frontend Quality, Contract & Tests:** regenerate OpenAPI TS types and verify `git diff --exit-code` (zero schema drift), `pnpm lint`, `pnpm typecheck`, `pnpm test`, `pnpm build`.
3. Run every lint, typecheck, security scan, schema check, and test suite locally to confirm green before merge.
