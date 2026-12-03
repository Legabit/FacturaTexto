# Phase 1 Validation & Merge Criteria

**Phase:** 1  
**Branch:** `feat/phase-1-portal-auth-catalogs-custom-fields`  
**Date:** 2026-12-03  
**References:** `specs/roadmap.md`, `specs/security-and-testing.md`

Phase 1 is complete and eligible to merge into `main` only when **every** functional, security, coverage, and CI gate below passes with zero exceptions.

---

## 1. Auth, Session Hardening & Admin Isolation

- [ ] **Self-Service Signup:** `POST /api/auth/register/` atomically creates `User`, `Organization`, and `ADMIN` `Membership`, sets `HttpOnly` session cookie, and rejects invalid RFC/email/weak password cleanly.
- [ ] **Session & CSRF Protection:** `POST /api/auth/login/`, `/logout/`, and all state-changing routes require valid CSRF token when session-authenticated; cookies enforce `HttpOnly` and `SameSite=Lax` (`Secure=True` in prod).
- [ ] **User Profile & Multi-Org Discovery:** `GET /api/auth/me/` returns only the authenticated user's profile and active memberships (never exposing `password`, `totp_secret`, or other users' memberships).
- [ ] **Invite Token Lifecycle:** `POST /api/auth/accept-invite/` validates single-use SHA-256-hashed token + expiration, sets Argon2 password, and rejects replayed or expired tokens.
- [ ] **Django Admin Isolation:** `/internal-admin/` grants access exclusively to internal `is_staff=True, is_superuser=True` operators; tenant `ADMIN` accounts are denied (`302`/`403`).

---

## 2. Organization Fiscal Profile, S3 Logo & Team Governance

- [ ] **Fiscal Profile RBAC:** Active members can `GET /api/organization/`; only `ADMIN` can `PATCH`; `GENERATOR`/`VIEWER`/`SUPERVISOR` writes return `403`.
- [ ] **Private S3 Logo Upload (LocalStack):** `POST /api/organization/logo/` stores valid PNG/JPEG/WebP under `tenants/{org_id}/assets/logo.{ext}` in private S3 and returns a working 60-second presigned GET URL.
- [ ] **Malicious Upload Defense:** Oversized files (`> 2 MB`), SVG/HTML files (`<svg onload=...>`), and disguised non-image binaries are rejected (`400`).
- [ ] **Team & 1-to-1 Governance:**
  - Independent `portal_role` (`ADMIN | SUPERVISOR | GENERATOR | VIEWER | NONE`) and `whatsapp_role` (`SUPERVISOR | GENERATOR | NONE`) work across single-org and multi-org users.
  - Creating/updating an active `GENERATOR` on either channel without a same-org active `ADMIN`/`SUPERVISOR` is rejected (`400`).
  - Attempting to deactivate or demote a Supervisor while active Generators remain linked returns `400` and preserves DB integrity.
  - Phone numbers normalize via `normalize_mx_phone`; invalid numbers are rejected (`400`).

---

## 3. Customers, Item Templates & `TaxCalculatorService`

- [ ] **PostgreSQL RLS Enforcement:** `Customer`, `ItemTemplate`, `OrganizationCatalog`, `OrganizationCatalogEntry`, `InvoiceFieldDefinition`, and `TeamInvite` all enforce `ENABLE + FORCE ROW LEVEL SECURITY` under `app_runtime`.
- [ ] **Catalog CRUD & Validation:** Validated Mexican RFCs, SAT `ClaveProdServ` (8 digits), `ClaveUnidad`, positive decimal unit prices, and `tax_config` schemas persist and filter cleanly; `VIEWER`/`GENERATOR` cannot mutate catalogs (`403`).
- [ ] **`TaxCalculatorService` Accuracy & Fuzz Gate:**
  - Exact `Decimal` (`ROUND_HALF_UP`) verified across standard IVA (`16%`, `8%`, `0%`, `EXEMPT`), RESICO (`1.25%` ISR retention), and IEPS (percentage and fixed per-unit).
  - **`Hypothesis` (`>= 1,000` examples):** Zero unhandled exceptions, NaN/Inf leaks, or penny-rounding drift across arbitrary valid line-item quantities, prices, and tax combinations.

---

## 4. Company-Defined Fields & `CustomFieldEngine` Security

- [ ] **Zero Dynamic DDL:** No `ALTER TABLE` or dynamic schema changes executed when creating/updating/deleting `InvoiceFieldDefinition` or `OrganizationCatalog`.
- [ ] **`DB_ENTITY_FIELD` Path Allowlist:**
  - Allowlisted paths (e.g., `customer.internal_code`, `customer.default_payment_form`, `customer.credit_days`, `customer.extra_attributes.<key>`, `item_template.sku`) resolve accurately with optional user override.
  - Disallowed traversal paths (e.g., `created_by__password`, `user__password`, `organization__provider_org_id`, `__class__`) are rejected at **both** definition creation (`400`) and runtime evaluation.
- [ ] **`DB_CATALOG_SELECT` Tenant Boundary:** Binding an `InvoiceFieldDefinition` to another organization's `OrganizationCatalog` UUID fails (`400`/`403`); valid bindings render and validate active entries only.
- [ ] **ReDoS Prevention (`google-re2`):** Malicious catastrophic-backtracking regexes (e.g., `(a+)+$`, `([a-zA-Z]+)*`) and oversized patterns fail validation; valid `re2` regexes and safe presets evaluate in linear time.
- [ ] **HTML / SSRF / PDF-Injection Defense (`Hypothesis >= 1,000` examples):**
  - Open fields (`TEXT`, `NUMBER`, `DATE`, `EMAIL`) and `PDF_CUSTOM_SECTION` / `EMAIL_METADATA` mappings sanitize control chars and strictly HTML-escape all outputs via `django.utils.html.escape()`.
  - Fuzzing with `<script>`, `<iframe>`, `<img src="http://169.254.169.254/...">`, SQLi strings, oversized Unicode, and control chars produces zero unescaped HTML tags or unhandled exceptions.

---

## 5. Negative Security Suite (IDOR & SQLi Exit Gate)

- [ ] **Tampered `X-Organization-ID`:** Requests carrying another tenant's UUID or malformed UUID return `403` across every Phase 1 endpoint.
- [ ] **Cross-Tenant Object UUIDs:** Attempting `GET`/`PATCH`/`DELETE` on `/api/customers/{org_b_uuid}/`, `/api/item-templates/{org_b_uuid}/`, `/api/custom-catalogs/{org_b_uuid}/`, `/api/invoice-fields/{org_b_uuid}/`, or `/api/team/memberships/{org_b_uuid}/` while authenticated in Org A fails (`404`/`403`) with zero data leakage.
- [ ] **SQLi Search/Filter Negative Suite:** Sending `' OR 1=1 --`, `"; DROP TABLE customers_customer; --`, and stacked query payloads to all `?search=` and filter params returns safe empty/filtered responses with zero 500s and zero SQL errors.

---

## 6. Coverage, OpenAPI Contract, Frontend & DevSecOps CI Gates

| Gate | Requirement |
| :--- | :--- |
| **Backend Overall Coverage** | `>= 90%` line/branch coverage across `backend/apps/`. |
| **Critical Module Coverage** | **100%** on `apps/tenancy/`, `apps/core/phone.py`, `apps/catalogs/tax.py`, `apps/catalogs/custom_fields.py`, and security/permission guards. |
| **OpenAPI Schema & TS Parity** | `manage.py spectacular --validate --fail-on-warn` succeeds (0 warnings); regenerated `frontend/src/api/schema.d.ts` has 0 diff in CI. |
| **Frontend Checks (`Vitest` + `MSW`)** | `pnpm lint` (including `react/no-danger: error`), `pnpm typecheck`, `pnpm test` (`>= 85%` coverage on critical portal workflows), and `pnpm build` all pass. |
| **Security & Static Scans** | `gitleaks`, `Bandit`, `Semgrep` (OWASP + custom SQL/RLS/React rules), `pip-audit`, `pnpm audit --audit-level=high`, `Checkov`, `ruff`, `mypy`, and GitHub Actions CI all pass green. |
