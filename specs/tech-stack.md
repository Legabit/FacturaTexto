# FacturaTexto — Technical Stack & Infrastructure Specification

## 1. Core Application Stack

| Layer | Technology | Rationale & Constraints |
| :--- | :--- | :--- |
| **Backend Runtime** | **Python 3.12+** | Baseline runtime across API, webhooks, workers, and tooling. |
| **Backend Framework** | **Django 5.2 LTS + Django REST Framework (DRF)** | Long-term support release (security updates through April 2028), mature ORM, migrations, JSON APIs for React, webhook ingestion, and isolated internal Superadmin panel. |
| **API Schema & Contract Typing** | **`drf-spectacular` (OpenAPI 3)** | Generates strict OpenAPI schemas and auto-generated TypeScript clients to prevent backend/frontend drift. |
| **Tenant Web Portal UI** | **React + TypeScript + Vite + Tailwind CSS** | Standalone SPA isolated from internal Django Admin; uses **TanStack Query** for server state and **React Router** for routing. |
| **Portal Authentication** | **Django Session Auth (`HttpOnly` Cookies) + CSRF + Argon2** | Served under one unified origin (`app.facturatexto.com` + `/api/*`) via CloudFront; active tenant sent via `X-Organization-ID` header and verified against `Membership`. |
| **Cryptography & Validation** | **`cryptography` (Python)** + **`google-re2`** | In-memory X.509 validation for `.cer`/`.key` pairs (password, key match, RFC match, CSD vs. e.firma, expiration); linear-time regex validation (`re2`) preventing ReDoS on custom open fields. |
| **Dependency Management** | **`uv` (Backend) / `pnpm` (Frontend)** | Fast, deterministic lockfiles for Python and Node workspaces. |
| **Testing & DevSecOps** | **`pytest`, `pytest-django`, `Hypothesis`, `factory_boy`, `Vitest`, `MSW`, `Playwright`, `ruff`, `mypy`, `Bandit`, `Semgrep`, `gitleaks`, `pip-audit`, `Trivy`, `Checkov`, `OWASP ZAP`** | Enforced formatting, static typing, multi-layer testing, and automated CI/CD security gates. |

## 2. Data & Multi-Tenancy Architecture

* **Primary Database:** **PostgreSQL 17** on **AWS RDS** (standard support through February 2030).
  * ACID transactions and `SELECT FOR UPDATE` row locking for atomic cross-channel approvals, usage metering, and Banorte billing locks.
  * `JSONB` columns with GIN indexes where appropriate for `ConversationSession.draft_data`, `InvoiceDraft.payload`, `InvoiceDraft.custom_fields`, `Invoice.custom_fields`, and sanitized Banorte transaction audits.
* **Multi-Tenancy Strategy:** **Shared Schema (`organization_id`) + Defense in Depth**.
  * **Application Layer:** `contextvars.ContextVar` bound by DRF tenant middleware (verifying `X-Organization-ID` against active `Membership`) and explicit context managers in WhatsApp webhooks and SQS workers.
  * **Database Layer:** **PostgreSQL Row-Level Security (RLS)** enabled on all tenant-owned tables (`Customer`, `ItemTemplate`, `OrganizationCatalog`, `OrganizationCatalogEntry`, `InvoiceFieldDefinition`, `InvoiceDraft`, `Invoice`, `UsageLedger`, `Subscription`, `PaymentMethod`, `BillingCharge`).
  * **Parameterized Tenant Context:** Every tenant-scoped transaction sets context exclusively via parameterized `SELECT set_config('app.current_org_id', %s, true)`—never raw SQL string interpolation.
  * **Least-Privilege DB Roles:**
    * `app_runtime`: Used by ECS web and worker containers; holds `SELECT, INSERT, UPDATE, DELETE` only (no `SUPERUSER`, no `BYPASSRLS`, no DDL/table ownership).
    * `app_migrator`: Used exclusively by CI/CD migration tasks to execute schema changes and RLS policies.

## 3. External Service Integrations

| Integration | Provider | Usage Details |
| :--- | :--- | :--- |
| **WhatsApp Channel** | **Meta WhatsApp Cloud API** | Single shared WABA phone number. Interactive lists/buttons for guided drafting (including dynamic company catalogs and open fields), constant-time HMAC-SHA256 verification (`X-Hub-Signature-256`), `wamid` deduplication, Mexican phone canonicalization (`521` to `52` / E.164), and pre-approved **Utility Templates** for out-of-window Supervisor approvals. |
| **CFDI 4.0 Invoicing** | **Facturapi (Multi-Issuer API)** | `Organizations` API for pass-through CSD onboarding and SAT *Carta Manifiesto* signing link; CFDI 4.0 stamping (IVA, RESICO 1.25% ISR retention, IEPS, Status 202 recovery); live draft PDF previews and SAT customer validation for the React portal; escaped `pdf_custom_section` rendering for mapped company fields; basic SAT cancellation (`01`–`04`) and *acuse* download. |
| **Payments & Billing** | **Banorte Comercio Electrónico (Payworks 2.0 / Multicobros)** | Lower-cost Mexican bank acquiring gateway with **3D Secure (3DS)** and **Cybersource** fraud prevention. Card onboarding uses Banorte's hosted *Ventana de Comercio Electrónico* + tokenization (minimizing PCI-DSS scope). Django owns the subscription cycle, overage calculation, EventBridge-scheduled recurring charges, dunning engine, and Multicobros reconciliation (with Virtual Terminal fallback for manual billing). |

## 4. AWS Cloud Infrastructure (Provisioned via Terraform)

| AWS Service | Role in Architecture | Security & Scaling Configuration |
| :--- | :--- | :--- |
| **AWS WAF** | Perimeter defense attached to CloudFront & ALB. | AWS Managed SQLi Rule Set, Common Rule Set (OWASP), Known Bad Inputs, and per-IP rate limiting. |
| **AWS CloudFront + S3 (Frontend)** | Hosts and distributes the compiled React SPA. | Private S3 bucket via Origin Access Control (OAC), TLS 1.3, strict CSP/HSTS headers; proxies `/api/*` and `/webhooks/*` to ALB under one origin. |
| **AWS ECS (Fargate)** | Runs stateless Django/DRF API + Webhook containers and Async Worker containers. | Multi-stage `python:3.12-slim` non-root images; autoscaling on CPU and SQS queue depth. |
| **AWS RDS (PostgreSQL 17)** | Primary transactional database. | Private subnets only, Multi-AZ in production, KMS encryption at rest, enforced TLS (`rds.force_ssl=1`), automated encrypted backups. |
| **AWS SQS (+ DLQ)** | Decouples webhooks, web actions, and billing from external APIs. | Encrypted queues (`invoice-stamping`, `invoice-cancellation`, `email-delivery`, `whatsapp-outbound`, `billing-charges`), each backed by a Dead Letter Queue. |
| **AWS EventBridge Scheduler** | Triggers recurring platform jobs. | Daily billing cycle close, Banorte recurring/overage charge enqueueing, dunning retries, expired WhatsApp session cleanup, CSD expiry reminders, and nightly Banorte reconciliation. |
| **AWS S3 (Fiscal Artifacts)** | Durable archival of XML, PDF, cancellation *acuses*, and tenant logos. | Private bucket, Block Public Access ON, SSE-KMS encryption, strict tenant prefix: `tenants/{org_id}/invoices/{year}/{month}/{sat_uuid}.{xml,pdf}`. Accessed solely via 60-second presigned URLs after RLS ownership check. |
| **AWS SES** | Outbound customer invoice emails and billing/dunning notices. | Single verified platform domain (`facturacion@facturatexto.com`) with SPF, DKIM, and DMARC (`p=quarantine`/`reject`). Invoice emails display tenant name and set tenant `Reply-To`, attaching PDF + XML. |
| **AWS Secrets Manager** | Central secret store (Meta tokens, Facturapi master key, Banorte Payworks merchant/affiliation credentials, RDS passwords, Django `SECRET_KEY`). | Injected at runtime via scoped IAM task roles; rotation-ready; never stored in repos or plaintext `.env` in cloud environments. |
| **AWS CloudWatch + Sentry** | Structured observability and alerting. | JSON logs carrying `org_id`, `user_id`, `draft_id`, `wamid`, and `billing_charge_id` with automated PII/secret scrubbing. CloudWatch Alarms fire on any DLQ message count > 0, elevated 5xx, or payment/stamping failure spikes. |

## 5. Core Domain Data Model

* **`Organization`:** Tenant root (`id`, `name`, `rfc`, `tax_regime`, `postal_code`, `provider_org_id`, `csd_serial`, `csd_valid_until`, `manifest_signed_at`, `reply_to_email`, `cc_email`, `logo_s3_key`, `billing_status`, `is_active`).
* **`User`:** Unified platform identity (`id`, `email`, `phone_number` normalized E.164, Argon2 password hash, MFA TOTP secret if enabled).
* **`Membership`:** Many-to-Many pivot (`user`, `organization`, `portal_role` [`ADMIN | SUPERVISOR | GENERATOR | VIEWER | NONE`], `whatsapp_role` [`SUPERVISOR | GENERATOR | NONE`], `supervisor_membership` nullable FK enforced via DB constraint to belong to the same `organization` and hold Supervisor authority whenever user is `GENERATOR` on *either* channel, `is_active`).
* **`Customer`:** Tenant-scoped frequent recipients (`organization`, `rfc`, `legal_name`, `tax_regime`, `postal_code`, `email`, `internal_code`, `default_payment_form`, `default_cfdi_use`, `credit_days`, `extra_attributes` JSONB).
* **`ItemTemplate`:** Tenant-scoped editable product/service templates (`organization`, `name`, `description`, `sku`, `sat_product_key`, `sat_unit_key`, `default_unit_price`, `tax_config` JSONB for IVA, RESICO 1.25% ISR retention, and IEPS).
* **`OrganizationCatalog` & `OrganizationCatalogEntry`:** Tenant-defined database lookup tables (`organization`, `slug`, `name` -> `code`, `label`, `metadata` JSONB, `is_active`, `display_order`) powering company-specific dropdowns/lists (e.g., Branches, Cost Centers, Projects, Sales Reps).
* **`InvoiceFieldDefinition`:** Metadata schema for company-defined invoice fields:
  * `organization`, `key` (slug, unique per org), `label`, `prompt_text`, `applies_to` (`INVOICE_HEADER | LINE_ITEM`), `display_order`, `is_required`, `is_active`.
  * `source_type`: `DB_ENTITY_FIELD | DB_CATALOG_SELECT | OPEN_FIELD | FIXED_DEFAULT`.
  * `source_config` (`JSONB`):
    * For `DB_ENTITY_FIELD`: allowlisted model path (e.g., `customer.internal_code`, `customer.default_payment_form`, `customer.credit_days`, `customer.extra_attributes.<key>`, `item_template.sku`) + `allow_user_override` boolean.
    * For `DB_CATALOG_SELECT`: `catalog_id` (FK-validated to same `organization`).
    * For `OPEN_FIELD`: `data_type` (`TEXT | NUMBER | DATE | EMAIL`), `min_length`, `max_length`, `min_value`, `max_value`, `validator_preset` (or `re2`-verified safe regex).
    * For `FIXED_DEFAULT`: static `default_value`.
  * `target_mapping`: `INTERNAL_METADATA | PDF_CUSTOM_SECTION | EMAIL_METADATA | CFDI_SERIES | CFDI_EXTERNAL_ID | CFDI_PAYMENT_FORM | CFDI_USE | CFDI_CONDITIONS | ITEM_SKU`.
* **`ConversationSession`:** Active WhatsApp FSM state (`phone_number`, `active_organization`, `current_state`, `draft_data` JSONB including dynamic field progress pointer, `expires_at`).
* **`InvoiceDraft`:** Omnichannel approval source of truth (`id`, `organization`, `created_by`, `assigned_supervisor`, `approved_by`, `source_channel` [`WHATSAPP | WEB_PORTAL`], `resolution_channel` [`WHATSAPP | WEB_PORTAL | AUTO_SUPERVISOR`], `status`, `payload` JSONB, `custom_fields` JSONB, `idempotency_key`, `rejection_reason`).
* **`Invoice`:** Immutable stamped CFDI record (`id`, `organization`, `draft`, `sat_uuid`, `status`, `subtotal`, `tax_breakdown` JSONB, `total`, `custom_fields` JSONB, `xml_s3_key`, `pdf_s3_key`, `cancellation_reason`, `cancellation_acuse_s3_key`, `emitted_at`, `cancelled_at`).
* **`Subscription` & `PaymentMethod`:** Plan details (`plan_code`, `monthly_base_price`, `included_quota`, `overage_unit_price`, `current_period_start`, `current_period_end`, `status`) and Banorte tokenized card reference (`banorte_token`, `card_last4`, `card_brand`, `exp_month`, `exp_year`).
* **`UsageLedger` & `BillingCharge`:** Monthly stamped counters (`included_quota`, `stamped_count`, `overage_count`) and immutable Banorte payment attempt log (`idempotency_key`, `base_amount`, `overage_amount`, `total_amount`, `banorte_reference`, `auth_code`, `status`, `retry_count`, `raw_response` sanitized JSONB).
* **`WebhookEvent`:** Inbound Meta deduplication log (`wamid` unique, `payload_hash`, `received_at`, `processed_at`).

## 6. Local Development Parity

Docker Compose runs `backend` (Python 3.12+ Django 5.2 LTS), `frontend` (React/Vite), PostgreSQL 17 (with both `app_migrator` and RLS-restricted `app_runtime` roles configured), and **LocalStack** (emulating S3, SQS, and SES) for deterministic local development and CI execution.