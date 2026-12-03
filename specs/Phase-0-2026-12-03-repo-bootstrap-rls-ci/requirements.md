# Phase 0 Requirements: Repository Bootstrap, Multi-Tenant RLS & CI Security Gates

**Phase:** 0  
**Branch:** `feat/phase-0-repo-bootstrap-rls-ci`  
**Date:** 2026-12-03  
**References:** `specs/roadmap.md`, `specs/mission.md`, `specs/tech-stack.md`, `specs/security-and-testing.md`

---

## 1. Context & Objective

Establish the hardened `facturatexto` monorepo foundation before any tenant-facing business endpoints or integrations are built. Phase 0 delivers:
- Reproducible backend (`backend/`), frontend (`frontend/`), and local cloud emulation (`docker-compose.yml` with PostgreSQL 17 + LocalStack) workspaces.
- Defense-in-depth multi-tenancy enforced at both the application (`contextvars`) and database (PostgreSQL Row-Level Security under least-privilege `app_runtime`) layers.
- Core identity and governance models (`Organization`, `User`, `Membership`) with database-enforced 1-to-1 same-organization Supervisor invariants.
- Canonical Mexican E.164 phone number normalization for omnichannel user identity and future WhatsApp whitelisting.
- Automated DevSecOps CI gates enforcing static security analysis, secret scanning, dependency auditing, OpenAPI contract parity, and multi-tenant RLS verification on every PR.

---

## 2. Confirmed Architectural Decisions

| # | Decision Area | Confirmed Choice | Rationale |
| :--- | :--- | :--- | :--- |
| **D1** | **Phase 0 RLS Scope** | Enforce PostgreSQL RLS (`ENABLE` + `FORCE`) on `Membership` (SELECT policy allows `app.current_org_id` OR `app.current_user_id` for auth/org-discovery; INSERT/UPDATE/DELETE strictly require `app.current_org_id`) **plus** an abstract `TenantScopedModel` base class and a concrete RLS verification model gated strictly by `app.current_org_id`. | Proves real DB-layer tenant isolation in Phase 0 while establishing the reusable pattern for all Phase 1+ tenant tables (`Customer`, `ItemTemplate`, `InvoiceDraft`, etc.) and supporting safe multi-org login lookup. |
| **D2** | **Primary Keys & User Identity** | `UUIDv4` primary keys on all models (`Organization`, `User`, `Membership`, `TenantScopedModel`). Custom `User` authenticates via lowercase `email` (`USERNAME_FIELD`), with unique nullable canonical E.164 `phone_number` (`+52XXXXXXXXXX`). | Prevents sequential ID enumeration / IDOR across APIs and webhooks; cleanly supports web-only users (no phone) alongside omnichannel WhatsApp users. |
| **D3** | **Membership 1-to-1 Supervisor Constraint** | Enforce at the PostgreSQL layer via: (1) composite unique `(id, organization_id)` + composite FK `(supervisor_membership_id, organization_id)` guaranteeing same-org reference; (2) `CHECK` constraint requiring non-null `supervisor_membership_id` when active and `GENERATOR` on *either* `portal_role` or `whatsapp_role`, plus forbidding self-supervision; (3) PostgreSQL trigger verifying the referenced supervisor is active with `SUPERVISOR`/`ADMIN` authority and blocking deactivation/demotion/deletion of any supervisor with active linked Generators. | Guarantees fiscal governance invariants cannot be bypassed by bugs, raw ORM bulk updates, or concurrent writes. |
| **D4** | **Checkov & Frontend Scope** | `Checkov` scans Dockerfiles, `docker-compose.yml`, and GitHub Actions workflows in Phase 0 (Terraform IaC added in Phase 8). Frontend bootstraps a minimal runnable React + TypeScript + Vite + Tailwind + TanStack Query + React Router SPA with auto-generated OpenAPI TypeScript types and a passing `Vitest` + `MSW` `/api/health/` smoke test. | Keeps every CI security gate active and meaningful from commit 1 without premature Phase 8 Terraform boilerplate or Phase 1 UI scope creep. |

---

## 3. Functional & Technical Scope

### 3.1 Monorepo & Local Development Parity
- **`backend/` (Python 3.12+, `uv`):**
  - Django 5.2 LTS, Django REST Framework, `drf-spectacular`, `psycopg` (v3), `argon2-cffi`.
  - Tooling: `ruff`, `mypy` (`django-stubs`, `djangorestframework-stubs`), `pytest`, `pytest-django`, `pytest-cov`, `Hypothesis`, `factory_boy`, `bandit`, `pip-audit`.
  - Settings split (`base`, `local`, `test`, `production`) enforcing fail-fast defaults: `DEBUG = False` by default; `Argon2PasswordHasher` primary; production startup fails if `DJANGO_SECRET_KEY` (< 50 chars or missing) or `DJANGO_ALLOWED_HOSTS` is unset; hardened cookie/header defaults (`HttpOnly`, `Secure`, `SameSite=Lax`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `SECURE_HSTS_SECONDS >= 31536000` in prod).
  - `/api/health/` DRF endpoint verifying database connectivity and registered in OpenAPI 3 schema (explicit serializer `fields` allowlist; never `fields = "__all__"`).
  - Non-root multi-stage `python:3.12-slim` Dockerfile.
- **`frontend/` (Node 22 LTS, `pnpm`):**
  - React + TypeScript + Vite + Tailwind CSS + TanStack Query + React Router.
  - OpenAPI TypeScript contract generator (`openapi-typescript`) consuming the exported backend schema (`schema.yaml`).
  - `Vitest`, React Testing Library, `MSW`, ESLint (explicit rule banning `dangerouslySetInnerHTML`), strict TypeScript (`strict: true`, `noEmit`).
  - Minimal health-check view exercising TanStack Query + generated API types; non-root Dockerfile.
- **`docker-compose.yml`:**
  - PostgreSQL 17 with deterministic init scripts configuring `app_migrator` and `app_runtime`.
  - LocalStack (S3, SQS, SES services enabled) for local parity.
  - `backend` and `frontend` containers wired to PostgreSQL (`app_runtime` for runtime, `app_migrator` for migration commands) and LocalStack.

### 3.2 PostgreSQL Role Separation & RLS Engine
- **Database Roles:**
  - `app_migrator`: Owns schema objects; executes Django migrations and RLS DDL policies.
  - `app_runtime`: Used by Django API, webhook, worker processes, and runtime test suite. Holds `SELECT, INSERT, UPDATE, DELETE` on application tables (and `USAGE, SELECT` on sequences) only. Strictly `NOSUPERUSER`, `NOBYPASSRLS`, no DDL privileges, not table owner.
- **Parameterized Tenant Context (`apps/tenancy/`):**
  - `contextvars.ContextVar` tracking active `org_id` and optional `user_id`.
  - Context managers (`tenant_context(org_id)` and `user_context(user_id)`) wrapping `transaction.atomic()` and executing exclusively parameterized `SELECT set_config('app.current_org_id', %s, true)` / `SELECT set_config('app.current_user_id', %s, true)` (zero SQL string interpolation).
  - Fail-closed behavior: when no context is set, `current_setting('app.current_org_id', true)` returns empty/null and RLS returns 0 rows on `SELECT` and rejects `INSERT`/`UPDATE`/`DELETE`.
  - DRF tenant middleware skeleton reading `X-Organization-ID` (validating UUID format, verifying active `Membership` for authenticated users, binding `tenant_context` for the request transaction; rejecting tampered/unauthorized org IDs with `403`).
- **RLS Helper & Base Model:**
  - `TenantScopedModel` abstract base (`id` UUIDv4, `organization` FK, `created_at`, `updated_at`).
  - Migration helper utility applying `ENABLE ROW LEVEL SECURITY`, `FORCE ROW LEVEL SECURITY`, and standard `tenant_isolation` policies.
  - Concrete RLS-enforced models in Phase 0:
    1. `Membership` (SELECT: `org_id` match OR `user_id` match; INSERT/UPDATE/DELETE: `org_id` match only).
    2. `RLSTestRecord` (strictly `org_id` match for all operations; proves cross-tenant reads/writes fail at PostgreSQL layer even when Django `QuerySet` omits `.filter(organization=...)`).

### 3.3 Core Identity & Governance Models (`apps/accounts/`, `apps/organizations/`)
- **`Organization`:** `id` (UUIDv4), `name`, `rfc`, `tax_regime`, `postal_code`, `provider_org_id`, `csd_serial`, `csd_valid_until`, `manifest_signed_at`, `reply_to_email`, `cc_email`, `logo_s3_key`, `billing_status` (`TRIAL | ACTIVE | PAST_DUE | SUSPENDED | CANCELLED`), `is_active`, timestamps.
- **`User`:** `id` (UUIDv4), `email` (unique, case-insensitive/lowercased, `USERNAME_FIELD`), `phone_number` (unique nullable canonical E.164 `+52XXXXXXXXXX`), `full_name`, `is_active`, `is_staff`, `is_superuser`, `totp_secret` (nullable), timestamps. Argon2 password hashing verified.
- **`Membership`:** `id` (UUIDv4), `user` FK, `organization` FK, `portal_role` (`ADMIN | SUPERVISOR | GENERATOR | VIEWER | NONE`), `whatsapp_role` (`SUPERVISOR | GENERATOR | NONE`), `supervisor_membership` nullable self-FK, `is_active`, timestamps.
  - Constraints & triggers per Decision **D3**:
    - Unique `(user, organization)` and `(id, organization)`.
    - Composite FK `(supervisor_membership_id, organization_id)` referencing `Membership(id, organization_id)`.
    - `CHECK` requiring `supervisor_membership_id IS NOT NULL` when `is_active = TRUE` and (`portal_role = 'GENERATOR'` or `whatsapp_role = 'GENERATOR'`).
    - `CHECK` forbidding `supervisor_membership_id = id`.
    - PostgreSQL trigger ensuring referenced supervisor is active and holds `portal_role IN ('ADMIN', 'SUPERVISOR')` or `whatsapp_role = 'SUPERVISOR'`, and blocking supervisor deactivation/demotion/deletion while active Generators remain linked.

### 3.4 Canonical Mexican Phone Number Normalizer
- Pure function `normalize_mx_phone(raw: str) -> str` returning canonical E.164 `+52XXXXXXXXXX` (10 ASCII national digits).
- Accepted input variations:
  - 10-digit national numbers with arbitrary formatting spaces, hyphens, dots, parentheses (e.g., `55 1234-5678`, `(81) 1234.5678`).
  - `52` country code with optional `+` or `00` prefix (e.g., `+525512345678`, `52 55 1234 5678`, `00525512345678`).
  - Legacy/WhatsApp `521` mobile prefix with optional `+` or `00` prefix (e.g., `+5215512345678`, `5215512345678`, `00521 55 1234 5678`).
- Rejection rules (`InvalidPhoneNumberError`):
  - Empty/whitespace, non-string, oversized strings (> 64 chars).
  - Non-ASCII digits (e.g., Arabic-Indic/fullwidth digits), letters, control characters, SQLi/HTML payloads.
  - Non-Mexican country codes (e.g., `+1`, `+34`) or wrong national digit length (anything other than 10 digits after stripping valid `52`/`521` prefix).
- Guaranteed idempotency: `normalize_mx_phone(normalize_mx_phone(v)) == normalize_mx_phone(v)`.

### 3.5 Automated CI Security & Quality Gates (`.github/workflows/ci.yml`)
- `gitleaks`: Secret scanning across commits/PRs.
- `Bandit`: Python SAST (hard fail on HIGH/CRITICAL).
- `Semgrep`: OWASP Python/TypeScript rules + custom rules in `.semgrep/` blocking `.extra()`, `RawSQL`, interpolated SQL (`cursor.execute(f"...")` / `%`), `fields = "__all__"`, `dangerouslySetInnerHTML`, `subprocess`/`eval`/`exec`.
- `pip-audit` + `pnpm audit --audit-level=high`: Dependency vulnerability scanning.
- `Checkov`: Scans Dockerfiles, `docker-compose.yml`, and GitHub Actions workflows.
- Code quality & typing: `ruff check`, `ruff format --check`, `mypy`, ESLint, `tsc --noEmit`.
- OpenAPI schema drift check: exports schema via `drf-spectacular`, regenerates TS types, verifies zero uncommitted diff.
- Test jobs: `pytest` (against PostgreSQL 17 with `app_migrator` + `app_runtime`, coverage gates + `Hypothesis` fuzzing) and `Vitest` + `MSW` + production Vite build.

---

## 4. Explicit Out-of-Scope (Deferred to Later Phases)

- Session auth endpoints (`/api/auth/login`, `/logout`, `/me`), React auth guard, and org-switcher UI (Phase 1).
- Domain catalogs (`Customer`, `ItemTemplate`, `OrganizationCatalog`, `InvoiceFieldDefinition`, `CustomFieldEngine`) (Phase 1).
- Facturapi CSD onboarding, WhatsApp webhook/FSM, SQS workers, S3 archival, SES delivery, Banorte billing, Terraform AWS IaC (Phases 2–8).
