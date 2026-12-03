# Phase 0 Validation & Merge Criteria

**Phase:** 0  
**Branch:** `feat/phase-0-repo-bootstrap-rls-ci`  
**Date:** 2026-12-03  
**References:** `specs/roadmap.md`, `specs/security-and-testing.md`

Phase 0 is complete and eligible to merge into `master` only when **every** functional, security, and CI gate below passes with zero exceptions.

---

## 1. Local Environment & Monorepo Parity

| Check | Verification Command / Method | Pass Criteria |
| :--- | :--- | :--- |
| **Docker Compose Stack** | `docker compose up -d --build` | PostgreSQL 17, LocalStack (S3/SQS/SES), `backend`, and `frontend` reach healthy state with non-root app containers. |
| **PostgreSQL Role Separation** | Inspect roles (`\du`) and attempt DDL as `app_runtime` | `app_migrator` owns schema & runs migrations; `app_runtime` has `NOSUPERUSER`, `NOBYPASSRLS`, and fails `CREATE TABLE` / `ALTER TABLE` / `DROP TABLE`. |
| **Health Endpoint** | `GET /api/health/` | Returns HTTP `200` with DB status JSON conforming to OpenAPI 3 schema. |
| **Fail-Fast Production Settings** | Start Django with `DJANGO_SETTINGS_MODULE=config.settings.production` without `DJANGO_SECRET_KEY` or `DJANGO_ALLOWED_HOSTS` | Process aborts immediately on startup; `DEBUG` is `False`; `Argon2PasswordHasher` is primary. |

---

## 2. Multi-Tenant PostgreSQL RLS Proof (Hard Exit Gate)

All tests execute against real PostgreSQL 17 connecting as `app_runtime` (migrations applied by `app_migrator`):

- [ ] **Cross-tenant read isolation:** Seed `RLSTestRecord` rows in Org A and Org B; under `tenant_context(org_a.id)`, raw `RLSTestRecord.objects.all()` (intentionally omitting `.filter(organization=...)`) returns **only** Org A records (0 Org B records).
- [ ] **Fail-closed default:** Outside any `tenant_context`, `RLSTestRecord.objects.all()` returns 0 rows, and `INSERT` raises a PostgreSQL RLS violation (`InsufficientPrivilege` / `ProgrammingError`).
- [ ] **Cross-tenant write block:** Under `tenant_context(org_a.id)`, attempting `INSERT` with `organization_id=org_b.id`, or `UPDATE`/`DELETE` targeting Org B's UUID, fails / affects 0 rows at the PostgreSQL layer.
- [ ] **Membership dual-context RLS:**
  - Under `user_context(user.id)` (without `org_id`), user reads only their own `Membership` rows across orgs; cannot read other users' rows; **cannot** `INSERT`, `UPDATE`, or `DELETE` any `Membership`.
  - Under `tenant_context(org_a.id)`, reads and writes are strictly scoped to Org A; cross-org mutations fail at DB layer.
- [ ] **Transaction-local GUC reset:** After exiting `tenant_context(org_a.id)`, `current_setting('app.current_org_id', true)` is empty on the same pooled connection (no tenant leakage across requests).
- [ ] **TenantMiddleware enforcement:** Requests with invalid/missing UUID or an `X-Organization-ID` the authenticated user does not actively belong to receive HTTP `403`.
- [ ] **Parameterized `set_config` only:** Verified by unit test + Semgrep rule that `SELECT set_config('app.current_org_id', %s, true)` is used with zero SQL string interpolation.

---

## 3. Core Identity Models & Governance Constraints

- [ ] **UUIDv4 PKs:** `Organization`, `User`, `Membership`, and `TenantScopedModel` use `UUIDv4` PKs.
- [ ] **Argon2 Password Hashing:** Created `User` password hashes begin with `argon2$`.
- [ ] **User Identity Uniqueness:** Duplicate emails (case-insensitive) and duplicate normalized E.164 phone numbers are rejected; multiple `NULL` phone numbers are permitted.
- [ ] **1-to-1 Supervisor DB Enforcement (tested via both `.full_clean()` and raw `.objects.create()` / `.update()`):**
  - Active `Membership` with `portal_role=GENERATOR` (even if `whatsapp_role=NONE`) and `supervisor_membership=None` is rejected by PostgreSQL `CHECK`.
  - Active `Membership` with `whatsapp_role=GENERATOR` (even if `portal_role=NONE`) and `supervisor_membership=None` is rejected by PostgreSQL `CHECK`.
  - Self-supervision (`supervisor_membership_id = id`) is rejected by PostgreSQL `CHECK`.
  - Cross-organization supervisor (`supervisor.organization_id != generator.organization_id`) is rejected by PostgreSQL composite FK.
  - Linking a Generator to a `VIEWER` or `GENERATOR` (non-supervisor) or inactive `Membership` is rejected by PostgreSQL trigger.
  - Deactivating, demoting, or deleting a Supervisor while an active Generator remains linked is rejected by PostgreSQL trigger; succeeds once Generator is reassigned or deactivated.

---

## 4. Canonical Mexican Phone Normalizer (`Hypothesis` Fuzz Gate)

- [ ] **Deterministic normalization:** Valid 10-digit, `52`, `+52`, `0052`, `521`, `+521`, and `00521` variants with formatting punctuation all normalize to `+52XXXXXXXXXX`.
- [ ] **Strict rejection:** Non-Mexican codes, wrong lengths, letters, empty strings, oversized inputs, non-ASCII digits, and control characters raise `InvalidPhoneNumberError`.
- [ ] **`Hypothesis` fuzz suite (`>= 1,000` examples per property):**
  - Zero unhandled exceptions on arbitrary Unicode / SQLi / control-character strings.
  - Every accepted output matches `^\+52[0-9]{10}$`.
  - Idempotency holds for all valid inputs: `normalize_mx_phone(normalize_mx_phone(x)) == normalize_mx_phone(x)`.

---

## 5. Coverage, Contract & Frontend Gates

| Gate | Requirement |
| :--- | :--- |
| **Backend Overall Coverage** | `>= 90%` line/branch coverage across `backend/apps/`. |
| **Critical Module Coverage** | **100%** coverage on `apps/tenancy/` (RLS + context + middleware), `apps/core/phone.py`, and `Membership` constraint/validation logic. |
| **OpenAPI Schema & TS Parity** | `manage.py spectacular --validate --fail-on-warn` succeeds with 0 warnings; regenerated `frontend/src/api/schema.d.ts` has 0 diff in CI. |
| **Frontend Checks** | `pnpm lint` (including `react/no-danger`), `pnpm typecheck` (`tsc --noEmit`), `pnpm test` (`Vitest` + `MSW` health smoke test), and `pnpm build` all pass. |

---

## 6. DevSecOps CI Pipeline Gates (All Must Pass Green)

- [ ] **`gitleaks`:** 0 leaked secrets/tokens across commits.
- [ ] **`Bandit`:** 0 HIGH/CRITICAL findings.
- [ ] **`Semgrep`:** 0 findings across OWASP Python/TypeScript rules and custom `.semgrep/facturatexto-security.yml` rules (negative self-test confirms Semgrep catches `.extra()`, `RawSQL`, f-string `cursor.execute`, `fields = "__all__"`, and `dangerouslySetInnerHTML`).
- [ ] **`pip-audit` & `pnpm audit`:** 0 HIGH/CRITICAL patched CVEs.
- [ ] **`Checkov`:** 0 unresolved failures on `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, and `.github/workflows/ci.yml`.
- [ ] **`ruff` & `mypy`:** 0 lint, formatting, or strict type errors.
- [ ] **GitHub Actions CI:** Full workflow passes green on PR for branch `feat/phase-0-repo-bootstrap-rls-ci`.
