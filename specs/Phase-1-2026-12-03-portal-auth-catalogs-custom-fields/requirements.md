# Phase 1 Requirements: React Tenant Portal & DRF API — Auth, Team, Catalogs & Custom Invoice Fields

**Phase:** 1  
**Branch:** `feat/phase-1-portal-auth-catalogs-custom-fields`  
**Date:** 2026-12-03  
**References:** `specs/roadmap.md`, `specs/mission.md`, `specs/tech-stack.md`, `specs/security-and-testing.md`, `specs/stakeholder-input.md`

---

## 1. Context & Objective

Building on Phase 0's hardened monorepo, PostgreSQL Row-Level Security (`app_runtime` vs `app_migrator`), core identity models (`Organization`, `User`, `Membership`), and DevSecOps CI gates, Phase 1 delivers the multi-tenant DRF APIs and decoupled React Web Portal enabling Organization Admins to:
- Sign up, authenticate via hardened session cookies, and switch active organizations (`X-Organization-ID`).
- Configure their Organization Fiscal Profile (RFC, legal name, SAT tax regime including RESICO, postal code, email addresses, and private S3 logo).
- Manage their Team & WhatsApp/Portal whitelists with independent channel roles and enforced 1-to-1 Generator-to-Supervisor assignments.
- Maintain frequent `Customer` and editable `ItemTemplate` catalogs (with Day-1 IVA, RESICO 1.25% ISR retention, and IEPS tax calculation logic).
- Define reusable `OrganizationCatalog` lookup tables and metadata-driven `InvoiceFieldDefinition` rules (`DB_ENTITY_FIELD`, `DB_CATALOG_SELECT`, `OPEN_FIELD`, `FIXED_DEFAULT`) evaluated safely by `CustomFieldEngine`.

---

## 2. Confirmed Architectural Decisions

| # | Decision Area | Confirmed Choice | Rationale |
| :--- | :--- | :--- | :--- |
| **D1** | **Onboarding & Password Setup** | Self-service Organization Signup (`POST /api/auth/register/`) creating `User` + `Organization` + `ADMIN` `Membership` atomically, plus Admin team member creation with optional signed one-time invite/set-password email link dispatched via SES (`LocalStack` in dev/CI). | Enables frictionless self-service tenant onboarding while allowing Admins to add both WhatsApp-only users (no portal password required) and Portal users via secure one-time invite tokens. |
| **D2** | **Organization Logo Upload** | Backend-proxied multipart upload (`POST /api/organization/logo/`) enforcing <= 2 MB cap, strict PNG/JPEG/WebP magic-byte verification (SVG/HTML blocked), and private S3 storage under `tenants/{org_id}/assets/logo.{ext}`, paired with RLS/membership-verified 60-second presigned read URLs. | Prevents stored XSS via malicious SVG uploads, keeps S3 buckets completely private (`Block Public Access`), and eliminates browser CORS/presigned-POST policy complexity. |
| **D3** | **`TaxCalculatorService` & SAT Validation** | Build deterministic `Decimal`-based `TaxCalculatorService` (IVA, RESICO 1.25% ISR retention, IEPS) and strict SAT code format regex validation (`RFC`, postal code, `tax_regime`, `ClaveProdServ`, `ClaveUnidad`) in Phase 1; defer live Facturapi SAT validation to Phase 2/6. | Satisfies Phase 1's `Hypothesis` tax-math fuzz gate directly and shares one authoritative tax engine with Phases 3 and 6 without premature Facturapi coupling. |
| **D4** | **Portal Layout & TOTP MFA** | Responsive Tailwind sidebar SPA with Auth Guard, Org Switcher, and dedicated pages for Fiscal Profile, Team, Customers, Item Templates, Custom Catalogs, and Field Builder; isolate Django Admin at `/internal-admin/` for Superadmins only; defer TOTP MFA enrollment/login UI to a later phase (preserving `User.totp_secret` schema). | Keeps Phase 1 focused on core tenant administration while maintaining clean admin isolation and future MFA readiness. |

---

## 3. Functional & Technical Scope

### 3.1 Session Authentication, Org Switching & Admin Isolation
- **Endpoints (`apps/accounts/`):**
  - `GET /api/auth/csrf/`: Ensures CSRF cookie is issued for SPA bootstrap.
  - `POST /api/auth/register/`: Atomically creates `User`, `Organization`, and active `ADMIN` `Membership` inside `tenant_context(org.id)`, sets session cookie, returns user + memberships. Throttled.
  - `POST /api/auth/login/`: Validates email/password against `Argon2`, cycles session key, returns user + active memberships (queried inside `user_context(user.id)`). Throttled against brute force.
  - `POST /api/auth/logout/`: CSRF-protected session invalidation.
  - `GET /api/auth/me/`: Returns authenticated user profile (`id`, `email`, `full_name`, `phone_number`) and active memberships (`organization_id`, `organization_name`, `portal_role`, `whatsapp_role`). Never exposes password hashes or `totp_secret`.
  - `POST /api/auth/accept-invite/`: Validates signed/hashed single-use invite token (stored securely via SHA-256 hash + expiration on `TeamInvite`), sets user password (validated via `AUTH_PASSWORD_VALIDATORS`), marks token used.
- **Session & Cookie Hardening:** `HttpOnly`, `SameSite=Lax`, `Secure` (prod), CSRF enforcement on all mutating routes.
- **Django Admin Lockdown:** Mounted at `/internal-admin/` (configurable via env), enforcing `is_active=True`, `is_staff=True`, `is_superuser=True` (zero tenant users granted `is_staff`).

### 3.2 Organization Fiscal Profile & Private S3 Logo
- **Endpoints (`apps/organizations/`):**
  - `GET / PATCH /api/organization/` (requires `X-Organization-ID` + active `Membership`; `PATCH` restricted to `portal_role == ADMIN`).
  - Validates Mexican `rfc` (12-char moral / 13-char física format), `postal_code` (5 digits), `tax_regime` (SAT catalog codes including `626` RESICO, `601`, `612`, `625`, etc.), `name`, `reply_to_email`, `cc_email`.
  - `POST /api/organization/logo/`: Accepts multipart `file`; verifies size <= 2 MB and magic bytes (`PNG`, `JPEG`, `WebP`); uploads to S3 (`tenants/{org_id}/assets/logo.{ext}`) via `boto3` (`AWS_ENDPOINT_URL` for LocalStack); updates `Organization.logo_s3_key`.
  - `GET /api/organization/logo-url/` (or returned as read-only `logo_url` on profile): Returns 60-second presigned S3 GET URL when `logo_s3_key` is present.

### 3.3 Team & Whitelist Management (`apps/accounts/`)
- **Endpoints (scoped to `X-Organization-ID`, `ADMIN` required for writes; `SUPERVISOR`/`ADMIN` can view):**
  - `GET / POST /api/team/memberships/`
  - `PATCH / DELETE /api/team/memberships/{id}/`
  - `GET /api/team/supervisors/`: Lists active memberships with `ADMIN`/`SUPERVISOR` portal role or `SUPERVISOR` WhatsApp role in the active org.
- **Business & Governance Rules:**
  - Canonicalizes `phone_number` via `normalize_mx_phone` (returns structured 400 error on invalid Mexican numbers).
  - Supports multi-org users: adding an existing email/phone links that `User` via a new `Membership` in the active org without leaking their data from other orgs.
  - Enforces mandatory 1-to-1 `supervisor_membership` whenever `portal_role == GENERATOR` or `whatsapp_role == GENERATOR` is active.
  - Blocks Supervisor deactivation, demotion, or deletion while active Generators remain linked (returning clean DRF 400 error matching the PostgreSQL trigger).
  - Supports optional portal invite email dispatch (generating hashed single-use token + sending link via SES/LocalStack).

### 3.4 Frequent `Customer` Catalog (`apps/catalogs/` or `apps/customers/`)
- **Model (`Customer` inheriting `TenantScopedModel`, PostgreSQL RLS enabled & forced):**
  - `organization` (via `TenantScopedModel`), `rfc` (12/13-char validated, unique per active org or indexed `(organization, rfc)`), `legal_name`, `tax_regime`, `postal_code`, `email`, `internal_code`, `default_payment_form` (SAT 2-digit code), `default_cfdi_use` (SAT 3/4-char code), `credit_days` (`PositiveIntegerField` nullable/default 0), `extra_attributes` (`JSONField` validated dict of scalar string/number/bool values, key/size capped), `is_active`, timestamps.
- **API (`/api/customers/`, `/api/customers/{id}/`):**
  - Read: `ADMIN`, `SUPERVISOR`, `GENERATOR`, `VIEWER`. Write (`POST`/`PATCH`/`DELETE`): `ADMIN`, `SUPERVISOR` (or `ADMIN` only — let's allow `ADMIN` & `SUPERVISOR` or `ADMIN`? Roadmap: *"Organization Admins to manage fiscal profiles, team hierarchies, customers, editable templates..."*; let's restrict catalog/template/field writes to `ADMIN`, and allow `SUPERVISOR` & `GENERATOR` & `VIEWER` read access!).
  - Parameterized search (`?search=...` via ORM `icontains` on `legal_name`, `rfc`, `internal_code`) and `is_active` filtering.

### 3.5 Frequent `ItemTemplate` Catalog & `TaxCalculatorService`
- **Model (`ItemTemplate` inheriting `TenantScopedModel`, PostgreSQL RLS enabled & forced):**
  - `name`, `description`, `sku`, `sat_product_key` (8-digit `ClaveProdServ`), `sat_unit_key` (SAT `ClaveUnidad`), `default_unit_price` (`DecimalField(max_digits=12, decimal_places=4)` > 0), `tax_config` (`JSONField` schema-validated: `iva_rate` [`0.16` | `0.08` | `0.00` | `EXEMPT`], `isr_retention_rate` [`0.00` | `0.0125` RESICO], `ieps_type` [`NONE` | `PERCENT` | `FIXED`], `ieps_rate` / `ieps_amount`), `is_active`, timestamps.
- **`TaxCalculatorService` (`apps/catalogs/tax.py`):**
  - Pure `Decimal`-based line-item and invoice calculator (`ROUND_HALF_UP` to 2 decimals).
  - Computes `line_subtotal = quantity * unit_price`, `iva_amount`, `isr_retention_amount` (1.25% RESICO when enabled), `ieps_amount` (percent of subtotal or fixed * quantity), and `line_total = subtotal + iva + ieps - isr_retention`, plus invoice aggregation.
  - Rejects negative/NaN/Inf quantities, prices, or invalid tax rates.
- **API (`/api/item-templates/`, `/api/item-templates/{id}/`):**
  - Read: active members; Write: `ADMIN`.

### 3.6 Company-Defined Invoice Fields & Custom Catalogs Module
- **Models (all inheriting `TenantScopedModel`, PostgreSQL RLS enabled & forced):**
  - `OrganizationCatalog`: `slug` (unique per org), `name`, `description`, `is_active`, timestamps.
  - `OrganizationCatalogEntry`: `catalog` FK (`OrganizationCatalog`, validated same `organization`), `code`, `label`, `metadata` (`JSONField`), `display_order`, `is_active`, unique `(catalog, code)`.
  - `InvoiceFieldDefinition`:
    - `key` (slug `^[a-z][a-z0-9_]{0,63}$`, unique per org), `label`, `prompt_text`, `applies_to` (`INVOICE_HEADER | LINE_ITEM`), `display_order`, `is_required`, `is_active`.
    - `source_type`: `DB_ENTITY_FIELD | DB_CATALOG_SELECT | OPEN_FIELD | FIXED_DEFAULT`.
    - `source_config` (`JSONField` strictly validated per `source_type`).
    - `target_mapping`: `INTERNAL_METADATA | PDF_CUSTOM_SECTION | EMAIL_METADATA | CFDI_SERIES | CFDI_EXTERNAL_ID | CFDI_PAYMENT_FORM | CFDI_USE | CFDI_CONDITIONS | ITEM_SKU`.
- **`CustomFieldEngine` (`apps/catalogs/custom_fields.py`):**
  - **Zero Dynamic DDL:** Never executes `ALTER TABLE` or raw SQL.
  - **`DB_ENTITY_FIELD` Allowlist:** Permits ONLY explicit safe paths:
    - `customer.internal_code`, `customer.default_payment_form`, `customer.default_cfdi_use`, `customer.credit_days`, `customer.email`, `customer.extra_attributes.<safe_key>`, `item_template.sku`, `organization.postal_code`.
    - Rejects any non-allowlisted path, dunder traversal (`__`), or sensitive relation (`created_by__password`, `organization__provider_org_id`) at BOTH definition save time and runtime evaluation!
  - **`DB_CATALOG_SELECT`:** Verifies `catalog_id` belongs to the exact active `organization_id` (prevents cross-tenant catalog IDOR) and resolves/validates active `OrganizationCatalogEntry` codes.
  - **`OPEN_FIELD` (`TEXT | NUMBER | DATE | EMAIL`):**
    - Enforces `max_length` cap (`<= 500`), numeric `min_value`/`max_value`, valid ISO date (`YYYY-MM-DD`), email validation.
    - Regex validation: accepts server-defined safe `validator_preset` (`NONE`, `ALPHANUMERIC`, `PO_NUMBER`, `VEHICLE_PLATE`, `UUID`) OR custom regex compiled strictly with **`google-re2`** (linear-time O(n) evaluation, pattern length `<= 200`, rejecting unsupported/backtracking patterns or malformed regexes).
  - **`FIXED_DEFAULT`:** Resolves static configured default value cleanly without user input.
  - **Output Mapping & Injection Defense:**
    - For `PDF_CUSTOM_SECTION` and `EMAIL_METADATA`, strips control characters, rejects HTML/SSRF tags or escapes strictly via `django.utils.html.escape()`, guaranteeing zero unescaped `<script>`, `<iframe>`, `<img src="http://169.254.169.254/...">` in formatted outputs.
- **APIs:**
  - `/api/custom-catalogs/`, `/api/custom-catalogs/{id}/entries/`
  - `/api/invoice-fields/`, `/api/invoice-fields/{id}/`, plus `POST /api/invoice-fields/preview-validate/` (dry-run validation/resolution endpoint for builder testing & contract parity).

### 3.7 React Tenant Portal UI (`frontend/`)
- OpenAPI 3 schema exported (`schema.yaml`) and TypeScript client regenerated (`src/api/schema.d.ts`) via `openapi-typescript`.
- Auth Provider + CSRF cookie bootstrap + Protected Routes + Org Switcher (`X-Organization-ID` sent on all tenant-scoped requests, clearing/refetching TanStack Query cache on org change).
- Views:
  - `/login` & `/register` & `/accept-invite`
  - `/` (Dashboard / redirect to Fiscal Profile or active workspace)
  - `/fiscal-profile` (Org fiscal details + logo upload & presigned preview)
  - `/team` (Memberships table, invite/create modal, role selectors, 1-to-1 Supervisor picker, deactivation error handling)
  - `/customers` (Searchable CRUD table & modal/drawer)
  - `/item-templates` (CRUD + live IVA / RESICO 1.25% / IEPS config)
  - `/custom-fields` (Tabs/sections for `OrganizationCatalog` + entries manager and `InvoiceFieldDefinition` builder with dynamic `source_type` / `target_mapping` / `display_order` controls).
- Strictly zero `dangerouslySetInnerHTML` (enforced by ESLint + Semgrep).

---

## 4. Explicit Out-of-Scope (Deferred to Later Phases)

- Pass-through `.cer`/`.key` CSD upload & Facturapi Organizations / *Carta Manifiesto* (Phase 2).
- Meta WhatsApp Cloud API webhook, `ConversationSession` FSM, and Utility Templates (Phases 3–4).
- `InvoiceDraft`, `Invoice` stamping/cancellation, S3 XML/PDF archival, SES invoice dispatch (Phases 5–6).
- `Subscription`, `PaymentMethod`, `UsageLedger`, `BillingCharge`, Banorte Payworks 2.0 (Phase 7).
- TOTP MFA enrollment/verification UI (deferred; `User.totp_secret` preserved).
