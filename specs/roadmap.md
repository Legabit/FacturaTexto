# FacturaTexto — Phased Implementation Roadmap

Implementation progresses in small, verifiable phases. Every phase must pass both its functional exit criteria and the security/testing gates defined in `specs/security-and-testing.md` before advancing.

---

## Phase 0: Repository Bootstrap, Multi-Tenant RLS & CI Security Gates
**Goal:** Establish the `facturatexto` monorepo (`backend/` Python 3.12+ Django 5.2 LTS/DRF + `frontend/` React/TypeScript/Vite), local AWS emulation, core identity models, database-enforced RLS, and DevSecOps CI.

* **Deliverables:**
  * Monorepo configured with `uv`, Django 5.2 LTS, DRF, `drf-spectacular`, `ruff`, `mypy`, `pytest`, `Hypothesis` (`backend/`), React + TypeScript + Vite + Tailwind + TanStack Query + `Vitest` + `MSW` (`frontend/`), and Docker Compose (PostgreSQL 17 + LocalStack).
  * PostgreSQL role separation (`app_migrator` vs. RLS-restricted `app_runtime`) and parameterized `SELECT set_config('app.current_org_id', %s, true)` middleware/context manager.
  * Core models & constraints: `Organization`, `User` (Argon2 hashing), `Membership` (enforcing same-org Supervisor FK whenever `GENERATOR` is active on *either* WhatsApp or Web Portal).
  * Canonical Mexican phone number normalizer (`521` / `52` / 10-digit E.164).
  * CI workflow running `gitleaks`, `Bandit`, `Semgrep` (banning raw SQL interpolation), `pip-audit`, `pnpm audit`, `Checkov`, linters, type checks, and OpenAPI schema checks.
* **Exit Criteria:**
  * Automated RLS pytest suite proves cross-tenant reads/writes fail at the PostgreSQL layer even when Django `QuerySet` filters are intentionally omitted.
  * `Hypothesis` fuzz tests pass on the phone normalizer; all CI security gates pass green.

---

## Phase 1: React Tenant Portal & DRF API — Auth, Team, Catalogs & Custom Invoice Fields
**Goal:** Deliver the decoupled React portal and DRF APIs for Organization Admins to manage fiscal profiles, team hierarchies, customers, editable templates, and **company-defined database-backed & open invoice fields**.

* **Deliverables:**
  * Session-cookie authentication (`/api/auth/login`, `/logout`, `/me`) with CSRF protection, React auth guard, and active-org switcher (`X-Organization-ID`); Django Admin locked down to internal Superadmins.
  * Organization Fiscal Profile API & React view (RFC, legal name, tax regime including RESICO, postal code, S3 logo upload, `Reply-To` and CC emails).
  * Team & Whitelist management: independent Portal roles (`Admin`, `Supervisor`, `Generator`, `Viewer`, `None`) and WhatsApp roles (`Supervisor`, `Generator`, `None`); mandatory 1-to-1 Supervisor assignment for Generators; validation blocking Supervisor deactivation while active Generators remain linked.
  * Frequent `Customer` catalog API & React CRUD (RFC, legal name, tax regime, postal code, email, internal account code, default payment form/CFDI use, credit terms, custom attributes).
  * Frequent `ItemTemplate` API & React CRUD (SAT `ClaveProdServ`/`ClaveUnidad`, SKU, default description/price, and IVA / RESICO 1.25% ISR retention / IEPS tax rules).
  * **Company-Defined Invoice Fields & Custom Catalogs Module:**
    * `OrganizationCatalog` & `OrganizationCatalogEntry` CRUD in React/DRF (e.g., Branches, Cost Centers, Projects, Sales Reps).
    * `InvoiceFieldDefinition` Builder UI & DRF API supporting `DB_ENTITY_FIELD` (strict server-side allowlist of safe DB field paths), `DB_CATALOG_SELECT`, `OPEN_FIELD` (`TEXT | NUMBER | DATE | EMAIL` with safe presets / `google-re2` validation), and `FIXED_DEFAULT`, plus output mapping (`INTERNAL_METADATA`, `PDF_CUSTOM_SECTION`, `EMAIL_METADATA`, or standard CFDI fields) and step ordering.
    * `CustomFieldEngine` validation/resolution service with mandatory HTML escaping for `PDF_CUSTOM_SECTION` and email targets.
  * *Parallel Commercial Track:* Initiate Banorte Comercio Electrónico merchant onboarding and Payworks sandbox provisioning so bank lead time does not bottleneck Phase 7/8.
* **Exit Criteria:**
  * Automated IDOR & SQLi negative test suite passes across all Phase 1 endpoints (tampered `X-Organization-ID`, cross-tenant UUIDs, SQLi search strings, and disallowed `DB_ENTITY_FIELD` traversal attempts like `created_by__password`).
  * `Hypothesis` fuzz tests pass on IVA/RESICO/IEPS tax math and `CustomFieldEngine` open-field HTML/SSRF/ReDoS defenses.

---

## Phase 2: Pass-Through CSD & Carta Manifiesto Onboarding (Facturapi Sandbox)
**Goal:** Enable Organization Admins to complete full live-stamping readiness (`.cer`/`.key` upload + *Carta Manifiesto*) from React with zero local private-key retention.

* **Deliverables:**
  * DRF multipart upload endpoint with in-memory X.509 validator (`cryptography`): verifies password decryption, `.cer`/`.key` pair match, CSD vs. e.firma (FIEL) rejection, RFC match against `Organization.rfc`, and validity window (72-hour SAT LCO propagation warning).
  * Facturapi `Organizations` API client (sandbox): creates/updates tenant sub-organizations, uploads CSD via pass-through, and retrieves/tracks the tenant's SAT **Carta Manifiesto** signing link and status.
  * React Fiscal Credentials screen showing CSD serial, expiration date (`csd_valid_until`), Carta Manifiesto status badge/link, clear field-level validation errors, and EventBridge-scheduled expiration alerts (30, 15, and 7 days prior).
* **Exit Criteria:**
  * Valid SAT test CSD onboards cleanly to Facturapi Sandbox; invalid passwords, mismatched pairs, wrong RFCs, e.firma files, and oversized/malformed uploads are rejected cleanly.
  * Automated security tests prove `.key` bytes and passwords never appear in RDS, S3, `/tmp`, or captured log/Sentry streams.

---

## Phase 3: Shared Domain Engine, WhatsApp Webhook & Dynamic Conversational FSM
**Goal:** Build the channel-agnostic drafting services, sub-3-second Meta webhook gateway, and WhatsApp FSM incorporating editable templates and company-defined DB/open fields.

* **Deliverables:**
  * Channel-agnostic `InvoiceDraftService` enforcing server-authoritative IVA/RESICO/IEPS calculations and `CustomFieldEngine` resolution (shared by WhatsApp and Phase 6 React Invoice Builder).
  * Meta Cloud API webhook verification (`GET`) and `POST` handler with constant-time `X-Hub-Signature-256` HMAC validation, `WebhookEvent` deduplication by `wamid`, and sub-3-second acknowledgment.
  * Strict whitelist gate dropping/rate-limiting unregistered numbers; automatic tenant binding (1 org) or interactive `SELECT_ORGANIZATION` list (2+ orgs).
  * Database-backed `ConversationSession` FSM supporting:
    * Customer lookup/selection from frequent catalog.
    * Admin-defined `ItemTemplate` selection with inline editing (description, quantity, unit price) and multi-line support.
    * **Dynamic Company Field Steps** (ordered by `display_order`): auto-resolving `FIXED_DEFAULT` and `DB_ENTITY_FIELD` (with optional quick override), rendering interactive WhatsApp lists for `DB_CATALOG_SELECT`, and validating `OPEN_FIELD` replies inline.
    * Interactive payment form, payment method, and CFDI usage selection.
    * Full summary preview displaying subtotal, IVA, RESICO ISR retention, IEPS, custom field values, and total, plus global escape commands (`cancel`, `restart`) and session TTL cleanup.
* **Exit Criteria:**
  * End-to-end mocked webhook tests complete multi-item RESICO/IEPS drafts with both DB-catalog and open custom fields, reject forged HMAC signatures, and handle duplicate `wamid` payloads idempotently.

---

## Phase 4: Omnichannel 1-to-1 Approval Workflow & Out-of-Window Notifications
**Goal:** Implement channel-agnostic 1-to-1 approval routing, Meta Utility Template Supervisor notifications, and atomic cross-channel approval/rejection locking.

* **Deliverables:**
  * Channel-agnostic `ApprovalRoutingService`: Supervisors transition `InvoiceDraft` straight to `APPROVED` (`resolution_channel = AUTO_SUPERVISOR`) and enqueue stamping; Generators transition to `PENDING_APPROVAL` and notify only their assigned 1-to-1 Supervisor.
  * Outbound Meta **Utility Template** dispatcher notifying the assigned Supervisor outside Meta's 24-hour window with draft summary (including key custom fields) and `approve:<draft_uuid>` / `reject:<draft_uuid>` buttons.
  * Atomic approval/rejection service (`transaction.atomic()` + `SELECT FOR UPDATE`) re-verifying caller identity, `organization_id`, active `SUPERVISOR` role, and 1-to-1 Generator link; captures optional rejection reason and notifies the Generator.
* **Exit Criteria:**
  * Multithreaded concurrency tests prove simultaneous WhatsApp + API approval attempts trigger strictly 1 state transition and 1 stamping job.
  * Security tests confirm unauthorized numbers, wrong Supervisors, or cross-tenant actors cannot resolve drafts even with a valid `draft_uuid`.

---

## Phase 5: Async Stamping Worker, S3 Archival & AWS SES Delivery
**Goal:** Execute CFDI 4.0 stamping asynchronously, archive fiscal artifacts in tenant-isolated S3 paths, and deliver invoices via unified-domain AWS SES and WhatsApp.

* **Deliverables:**
  * AWS SQS consumer worker (with DLQ routing) restoring explicit `organization_id` RLS context on every message.
  * Idempotent Facturapi CFDI 4.0 stamping client using `InvoiceDraft.idempotency_key` (with Status 202 recovery), mapping IVA, RESICO 1.25% ISR retentions, IEPS, CFDI-mapped custom fields, and escaped `pdf_custom_section` entries.
  * XML and PDF archival to private SSE-KMS S3 under `tenants/{org_id}/invoices/{year}/{month}/{sat_uuid}.{xml,pdf}`, persisting the immutable `Invoice` record and `custom_fields`.
  * AWS SES dispatcher sending from the unified platform domain (`facturacion@facturatexto.com`) with tenant display name, tenant `Reply-To`, optional accounting CC, email-mapped custom metadata, and PDF + XML attachments.
  * WhatsApp completion/failure notifications to Generator and Supervisor.
* **Exit Criteria:**
  * LocalStack + Facturapi Sandbox integration and chaos tests verify successful stamping for RESICO/IEPS + custom PDF fields, clean retries/DLQ capture on 5xx/timeouts, and zero duplicate stamps.

---

## Phase 6: React Invoice Builder, Approval Queue, Repository & Basic Cancellation
**Goal:** Deliver full omnichannel invoicing, cross-channel approvals, searchable invoice archival, and basic SAT cancellations in the React Web Portal.

* **Deliverables:**
  * **React Invoice Builder & DRF Endpoints** (requiring `Idempotency-Key` header): select frequent customer (with live Facturapi SAT fiscal validation), pick/edit `ItemTemplate` line items, populate dynamically rendered `InvoiceFieldDefinition` inputs (auto-filled `DB_ENTITY_FIELD` bindings, searchable `DB_CATALOG_SELECT` dropdowns, validated `OPEN_FIELD` inputs), inspect live server-calculated tax breakdown and **Facturapi live PDF preview**, and submit through `InvoiceDraftService` + `ApprovalRoutingService`.
  * **Supervisor Web Approval Queue:** Lists all `PENDING_APPROVAL` drafts from assigned Generators (created on either WhatsApp or Web) with Approve/Reject controls synced back to WhatsApp notifications.
  * **Invoice Repository & Audit Trail:** Search/filter by status, date, customer RFC, SAT UUID, source channel, or `custom_fields` metadata; display full draft/approval history; serve 60-second RLS-verified S3 presigned URLs for XML, PDF, and cancellation *acuses*.
  * **Basic SAT Cancellation Workflow:** Select SAT cancellation motive (`01`–`04`, optional replacement UUID for `01`), enqueue async Facturapi cancellation, archive *acuse* in S3, and update `Invoice.status`.
* **Exit Criteria:**
  * Security tests confirm Generators cannot escalate via tampered payloads (e.g., client-supplied totals or `status="APPROVED"`) and cross-tenant presigned download attempts are denied.
  * Playwright E2E suite passes full omnichannel lifecycle: custom field creation -> Generator React draft -> Supervisor Web/WhatsApp approval -> presigned download -> SAT cancellation.

---

## Phase 7: Hybrid Subscription & Banorte Payworks 2.0 Billing Engine
**Goal:** Build the internal subscription, fair quota metering, and recurring payment engine backed by Banorte Comercio Electrónico (Payworks 2.0 / Multicobros).

* **Deliverables:**
  * `Subscription`, `PaymentMethod`, `UsageLedger`, and `BillingCharge` models supporting monthly subscription tiers, included free invoice quotas, and per-call overage pricing.
  * Atomic usage increment inside the post-stamping transaction exclusively upon receiving a valid `sat_uuid` (rejected drafts and failed stamping calls never consume quota).
  * Banorte Payworks 2.0 integration:
    * Hosted checkout (*Ventana de Comercio Electrónico*) + **3D Secure** + **Cybersource** + card tokenization (zero raw PAN/CVV on FacturaTexto servers).
    * Server-side tokenized recurring charge execution for cycle close (`base_price + overage_count * overage_unit_price`) with unique `(organization_id, billing_period_start)` lock and idempotency key.
    * Superadmin Virtual Terminal / manual reconciliation action and nightly Multicobros settlement check.
  * EventBridge + SQS billing & dunning runner: automated cycle billing, retry schedule (Day 1, Day 3, Day 7) with AWS SES payment-failure emails, and graceful `SUSPENDED` enforcement across both WhatsApp and React.
  * React Billing & Usage dashboard: plan details, remaining free allowance, accrued overage count, payment history, and hosted Banorte "Manage / Update Card" flow.
* **Exit Criteria:**
  * Automated security & concurrency tests verify zero overage within quota, exact 1-to-1 overage calculation, zero metering on failed/rejected invoices, rejection of client-tampered amounts, single charge under concurrent billing workers, and suspension enforcement.
  * Banorte Sandbox checkout, 3DS, tokenization, and tokenized recurring charge pass end-to-end.

---

## Phase 8: AWS Production Infrastructure, Banorte Certification & Go-Live
**Goal:** Provision hardened AWS environments via Terraform, complete external certifications/approvals, and pass pre-launch security audits.

* **Deliverables:**
  * Terraform IaC for VPC, RDS PostgreSQL 17 (Multi-AZ, KMS, TLS), ECS Fargate (API + Workers), ALB + CloudFront + S3 (React SPA) protected by **AWS WAF**, SQS + DLQs, EventBridge Scheduler, private KMS-encrypted fiscal S3 bucket, SES verified `facturatexto.com` domain (SPF/DKIM/DMARC), and Secrets Manager.
  * GitHub Actions CI/CD running full backend/frontend test suites, `Trivy`/`Checkov` scans, React build + CloudFront invalidation, zero-downtime ECS deploys, and safe `app_migrator` DB migrations.
  * Structured JSON logging, Sentry (backend + React), and CloudWatch Alarms (DLQ > 0, elevated 5xx, webhook latency, stamping/Banorte failure spikes).
  * Production cutover: **Banorte Payworks technical certification** & live affiliation credentials, Meta Business Verification & live Utility Templates, Facturapi production keys, **OWASP ZAP** staging DAST scan, and manual **OWASP WSTG** pre-launch audit.
* **Exit Criteria:**
  * Zero Critical/High findings across OWASP ZAP, WSTG audit, `Trivy`, and `Checkov`; AWS WAF SQLi/rate-limit rules verified; live Banorte certification, SES deliverability, and end-to-end WhatsApp + React invoice issuance, custom-field PDF rendering, metering, and cancellation smoke tests pass.