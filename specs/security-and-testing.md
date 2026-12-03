# FacturaTexto — Security, Transaction Integrity & Testing Constitution

Every pull request, API endpoint, WhatsApp state transition, dynamic field definition, and Banorte billing job must satisfy the security controls and automated testing gates below before merge.

---

## 1. Database, Injection & Dynamic Field Defense

1. **Zero String Interpolation in SQL:**
   * All database access must use the Django ORM with parameterized queries.
   * `.extra()`, `RawSQL`, `cursor.execute(f"...")`, and `%`-formatted SQL strings are strictly prohibited and blocked in CI via `Semgrep` and `Bandit`.
   * PostgreSQL RLS tenant context must be set exclusively via parameterized `SELECT set_config('app.current_org_id', %s, true)`.
2. **Least-Privilege Database Roles:**
   * Runtime containers authenticate as `app_runtime` (no `SUPERUSER`, no `BYPASSRLS`, no DDL permissions, not table owner). Only CI/CD migrations use `app_migrator`.
3. **Strict Validation & Safe Dynamic Fields (`InvoiceFieldDefinition`):**
   * **Zero Dynamic DDL:** Company-defined fields are never converted into database columns (`ALTER TABLE` is banned); values are stored exclusively in schema-validated `JSONB`.
   * **Allowlisted DB Entity Bindings:** `DB_ENTITY_FIELD` bindings may reference only an explicit server-side allowlist of safe field paths (e.g., `customer.internal_code`, `customer.default_payment_form`, `customer.credit_days`, `customer.extra_attributes.*`, `item_template.sku`). Arbitrary ORM path traversal (e.g., `created_by__password`, `organization__provider_org_id`, or cross-tenant relations) is rejected at both definition time and runtime.
   * **ReDoS Prevention:** Open-field regex validators must either select from server-defined safe presets or compile under `google-re2` (guaranteed linear-time evaluation) with strict pattern and input length caps (e.g., max 255–500 chars).
   * **PDF, HTML & Email Injection Prevention:** Any custom field mapped to Facturapi's `pdf_custom_section` or AWS SES email templates must be strictly plain text and HTML-escaped via `django.utils.html.escape()` before formatting—blocking `<script>`, `<iframe>`, and PDF-renderer SSRF tags (`<img src="http://169.254.169.254/...">`).
   * **Strict Serializer Allowlists:** DRF serializers must declare explicit `fields` lists (never `fields = "__all__"`). All uploads (`.cer`, `.key`, logos) enforce byte-size caps, structural validation, and zero shell execution (`subprocess`/`eval`/`exec` banned).
4. **XSS, CSRF & Header Hardening:**
   * Enforce strict CSP, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, TLS 1.3, and `SECURE_HSTS_SECONDS >= 31536000`.
   * React forbids `dangerouslySetInnerHTML`. Django cookies enforce `HttpOnly`, `Secure`, `SameSite=Lax`, and CSRF protection on all state-changing routes.
   * Any future CSV/Excel exports must neutralize formula injection prefixes (`=`, `+`, `-`, `@`).

---

## 2. Transaction Integrity (Omnichannel Invoicing & Banorte Billing)

### 2.1 Omnichannel Fiscal & Approval Integrity (Facturapi / CFDI 4.0)
* **Server-Authoritative Calculations:** React and WhatsApp inputs submit only customer IDs, template IDs, editable descriptions/quantities/unit prices, custom field values, and payment metadata—**never** client-calculated subtotals, IVA, RESICO ISR retentions, IEPS, or totals. Django computes all financial totals server-side inside `InvoiceDraftService`.
* **HTTP & Webhook Idempotency:**
  * Require an `Idempotency-Key` UUID header on `POST /api/invoices/drafts/`, `/submit/`, `/approve/`, `/reject/`, and `/cancel/`.
  * Deduplicate Meta webhooks via unique `WebhookEvent.wamid` prior to state processing.
  * Attach a deterministic `idempotency_key` (derived from `draft.id`) to every Facturapi stamping request and handle HTTP 202 recovery cleanly.
* **Atomic Cross-Channel Approvals:** Every approval/rejection (from WhatsApp Utility Template buttons or the React Approval Queue) runs inside `transaction.atomic()` with `select_for_update()` on `InvoiceDraft`, re-verifying caller `Membership` (`SUPERVISOR` or portal `ADMIN`), `is_active = True`, `organization_id`, and 1-to-1 Generator linkage.
* **Immutable Stamped Records:** Once `Invoice` receives a `sat_uuid`, financial fields and `custom_fields` are immutable; cancellations only transition status and attach cancellation metadata and `cancellation_acuse_s3_key`.
* **Zero CSD Retention:** `.key` bytes and passwords remain strictly in RAM during validation and pass-through upload; Django error filters, Sentry hooks, and CloudWatch loggers actively scrub secret keys, passwords, and tokens.

### 2.2 Payment & Billing Integrity (Banorte Payworks 2.0)
* **PCI-DSS Boundary Enforcement:** Card capture runs exclusively through Banorte's hosted *Ventana de Comercio Electrónico* with **3D Secure** and **Cybersource** fraud screening. Only opaque tokens, last-4 digits, brand, and expiry month/year are stored in `PaymentMethod`.
* **Server-Authoritative Billing Totals:** Monthly charges (`base_price + overage_count * overage_unit_price`) are computed exclusively from database-locked `Subscription` and `UsageLedger` rows—never from client payloads.
* **Double-Charge Prevention:** Each organization billing cycle creates a unique `BillingCharge` constrained on `(organization_id, billing_period_start)` with a unique `idempotency_key` before calling Banorte. Workers lock rows via `select_for_update(skip_locked=True)` so concurrent retries cannot double-bill.
* **Callback Verification & Reconciliation:** Validate Banorte callback authenticity, response codes, authorization codes, and exact currency/amount parity against the expected `BillingCharge` before activating/renewing subscriptions. Nightly reconciliation jobs compare local `BillingCharge` records against Banorte Multicobros settlement reports.

---

## 3. Authentication, Access Control & Perimeter Hardening

* **Zero Broken Access Control (OWASP A01):** Every API view enforces authentication, role-based permission checks, `X-Organization-ID` verification against active `Membership`, and PostgreSQL RLS.
* **Credential & Admin Protection:** Argon2 password hashing (`Argon2PasswordHasher`); mandatory TOTP MFA for Platform Superadmins (and optional/recommended MFA for Organization Admins); Django Admin isolated on an internal host/VPN allowlist with zero tenant accounts granted `is_staff`.
* **Fail-Fast Production Settings:** `DEBUG = False` by default; `DJANGO_SECRET_KEY` (50+ random chars) and `DJANGO_ALLOWED_HOSTS` must be injected from AWS Secrets Manager with startup failure if missing.
* **Constant-Time Webhook Signatures & Rate Limits:** Verify Meta `X-Hub-Signature-256` with `hmac.compare_digest` over raw bytes before JSON decoding. Combine AWS WAF rate limits with DRF throttling on auth, CSD upload, invoice drafting, and webhook endpoints.
* **Short-Lived Presigned Downloads:** S3 presigned URLs for XML/PDF/acuses expire in 60 seconds and are generated only after RLS confirms tenant ownership.

---

## 4. Multi-Layer Testing Strategy ("Test Everything")

No pull request merges without passing all automated test and security gates.

### 4.1 Test Pyramid & Coverage Gates

| Layer | Tooling | Mandatory Scenarios | Release Gate |
| :--- | :--- | :--- | :--- |
| **1. Backend Unit Tests** | `pytest`, `pytest-django`, `factory_boy` | Tax math (IVA, RESICO 1.25% ISR, IEPS), phone normalizer (`521`/`52`), CSD X.509 validator, `CustomFieldEngine` (all 4 source types & output mappings), FSM transitions, billing overage formulas. | **>= 90% overall**; **100%** on tax, RLS, custom-field security, approval & billing modules. |
| **2. Property-Based & Fuzz Tests** | **`Hypothesis`** | Fuzz-test decimal tax rounding, phone normalizer, RFC parser, WhatsApp message parser, and **open custom fields** (SQLi strings, HTML/SSRF tags, oversized Unicode, control chars, malicious regexes). | Zero unhandled exceptions, penny-rounding drift, or unescaped HTML across 1,000+ generated cases/module. |
| **3. Negative Security & Multi-Tenant Suite** | `pytest` (security harness) | Cross-tenant IDOR attempts, tampered `X-Organization-ID` headers, raw `Model.objects.all()` proving **PostgreSQL RLS blocks leaks**, SQLi payloads (`' OR 1=1 --`, stacked queries) on every filter/search endpoint, **disallowed `DB_ENTITY_FIELD` path traversal attempts** (e.g., `created_by__password`), forged Meta HMAC signatures, and Generator role-escalation attempts (`status="APPROVED"`). | **100% pass** on every PR; zero bypasses. |
| **4. Concurrency & Race-Condition Tests** | `pytest-django` (`transactional_db`) + `ThreadPoolExecutor` | **Cross-channel simultaneous approvals** (WhatsApp webhook + React `POST /approve/` fired concurrently), duplicate `wamid` bursts, duplicate HTTP `Idempotency-Key` bursts, parallel `UsageLedger` increments, and overlapping Banorte billing workers. | Strictly 1 state transition, 1 Facturapi call, 1 quota increment, and 1 Banorte charge. |
| **5. Integration & Chaos/Failure Tests** | **LocalStack** (S3/SQS/SES) + `responses`/`respx` | Facturapi timeouts, HTTP 202 recovery, 5xx/SAT rejections, Banorte 3DS declines & network drops, S3 upload retries, SES bounces, and SQS DLQ routing. | Graceful retries, DLQ capture, and zero quota consumption on failed stamps. |
| **6. API Contract Tests** | `drf-spectacular` + OpenAPI TS generator | Verifies Django DRF responses against OpenAPI schema and fails CI if React TypeScript API types drift. | Zero schema drift. |
| **7. Frontend Tests** | `Vitest` + React Testing Library + `MSW` | Session/CSRF auth, org switcher isolation, CSD error feedback, **dynamic custom field form builder & catalog manager**, Invoice Builder live tax/PDF preview, Approval Queue, cancellation modal, and Banorte billing views. | **>= 85%** coverage on critical portal workflows. |
| **8. End-to-End (E2E) Tests** | **Playwright** | Full Dockerized journeys (Django + React + LocalStack): tenant onboarding, CSD upload, 1-to-1 team linking, creating both DB-catalog & open custom fields, drafting in React & via simulated WhatsApp webhook, cross-channel Supervisor approval, PDF/XML presigned download, and SAT cancellation. | Mandatory pass on staging & release branches. |

### 4.2 Automated DevSecOps CI/CD Gates

| Gate | Tool | Cadence | Failure Policy |
| :--- | :--- | :--- | :--- |
| **Secret Scanning** | `gitleaks` | Pre-commit + Every PR | Hard fail on any detected secret/token/key. |
| **SAST (Python & TS)** | **`Bandit`** + **`Semgrep`** (OWASP + custom SQL/RLS rules) | Every PR | Hard fail on HIGH/CRITICAL findings or raw SQL interpolation / unsafe sinks. |
| **Dependency Audit (SCA)** | `pip-audit` + `pnpm audit` | Every PR + Nightly | Hard fail on HIGH/CRITICAL CVEs with patches available. |
| **Container & IaC Scan** | **`Trivy`** (Docker) + **`Checkov`** (Terraform) | Every PR + Build | Hard fail on public S3, wildcard IAM, unencrypted RDS, or critical OS CVEs. |
| **DAST (Dynamic Scan)** | **OWASP ZAP** (API + Baseline scan) | Nightly on Staging | Zero unresolved HIGH/MEDIUM alerts before production release. |
| **Pre-Launch Pentest** | Manual **OWASP WSTG** audit (SQLi, IDOR, Auth, Dynamic Fields, Payment Tampering) | Pre-Production Go-Live | All Critical/High findings patched and locked with pytest regressions before launch. |