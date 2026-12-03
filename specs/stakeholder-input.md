# FacturaTexto — Stakeholder Input Document

| Field | Details |
| :--- | :--- |
| **Document Type** | Stakeholder Input / Finalized Discovery Brief |
| **Product Name** | **FacturaTexto** |
| **Product Concept** | Multi-Tenant SaaS for Omnichannel CFDI 4.0 Invoicing (WhatsApp + React Web Portal) |
| **Target Market** | Mexican SMBs and accounting teams operating under SAT CFDI 4.0 (including RESICO and IEPS taxpayers) |
| **Version / Status** | v2.0 — Finalized Baseline (Aligned with `mission.md`, `tech-stack.md`, `security-and-testing.md`, and `roadmap.md`) |

---

## 1. Executive Summary & Problem Statement

Small and mid-sized businesses in Mexico frequently manage invoicing through unstructured WhatsApp chats between field staff, sales teams, and accountants. Re-keying fiscal details manually into invoicing portals introduces transcription errors, slows cash collection, weakens approval oversight, and leaves no consistent way to capture company-specific operational data (such as purchase orders, branch codes, sales reps, or project references) alongside each invoice.

**FacturaTexto** solves this by uniting a **centralized WhatsApp Business bot** and a **self-service React Web Portal** on top of one shared, hardened Django backend hosted on **AWS**. Whitelisted employees draft invoices from either channel using Admin-defined editable templates and company-configured database or open fields; Generators automatically route drafts to their assigned 1-to-1 Supervisor for approval (via WhatsApp or the web portal); and approved invoices are stamped asynchronously via **Facturapi**, archived in isolated AWS storage, and delivered to end customers by email from a unified platform domain.

---

## 2. Business Objectives

* **Accelerate omnichannel invoicing:** Let authorized staff draft, preview, approve, stamp, and deliver CFDI 4.0 invoices in minutes from either WhatsApp or the React Web Portal.
* **Enforce strict fiscal governance:** Restrict WhatsApp access strictly to whitelisted numbers, bind every Generator to exactly one designated Supervisor per organization, and enforce identical approval controls across both channels.
* **Adapt to each company's workflow:** Allow each organization to pre-define the extra invoice fields it requires—either pulling from existing company database records/catalogs or capturing open inputs—without custom engineering per tenant.
* **Enable self-service multi-tenant onboarding:** Provide every subscribing company with a dedicated React portal (isolated from internal Django Admin) to configure fiscal profiles, onboard Digital Seal Certificates (`.cer` / `.key`) and sign their SAT *Carta Manifiesto*, manage teams and catalogs, and execute basic cancellations.
* **Centralize WhatsApp infrastructure:** Serve all tenant organizations through **one shared WhatsApp Business phone number**, simplifying onboarding while supporting users who manage multiple companies.
* **Optimize SaaS unit economics:** Pair a monthly subscription (with an included free invoice allowance) and pay-per-call overage metering with **Banorte Comercio Electrónico (Payworks 2.0)** for lower domestic card processing fees.
* **Deliver bank-grade security and reliability:** Enforce defense-in-depth multi-tenancy, zero injection exposure, strict transactional idempotency, minimized PCI-DSS scope, and comprehensive automated testing from Day 1.

---

## 3. Target Users & Governance Roles

A single user identity (email + normalized E.164 phone number) may belong to multiple organizations with independent **Web Portal** and **WhatsApp** roles per organization.

| Role | WhatsApp Capabilities | React Web Portal Capabilities | Hard Constraints |
| :--- | :--- | :--- | :--- |
| **Organization Admin** | Optional (`SUPERVISOR`, `GENERATOR`, or `NONE`). | Full self-service setup (fiscal profile, CSD & *Carta Manifiesto*, team whitelist, 1-to-1 links, item templates, customer catalog, **custom DB/open invoice fields**, Banorte billing), invoice repository, basic SAT cancellations, **direct invoice creation & stamping**, and approval oversight. | Strictly isolated to assigned organization(s); zero access to platform internals or other tenants. |
| **Supervisor** | Draft & stamp invoices directly; approve or reject drafts submitted by assigned Generator(s). | **Draft & stamp invoices directly**; **approve/reject pending drafts** from assigned Generator(s) in the Web Approval Queue; download XML/PDF. | Cannot be deactivated while active Generators remain linked without reassignment first. |
| **Generator** | Draft invoices using editable templates & custom fields; submit to assigned Supervisor. | *(If granted `portal_role = GENERATOR`)* **Draft invoices in React** using the same templates & custom fields; submissions route to their assigned 1-to-1 Supervisor. | Linked to **exactly one** Supervisor per organization (enforced across both channels); cannot stamp directly. |
| **Viewer** | `NONE` | Read-only access to the invoice repository, audit trail, and XML/PDF downloads. | No create, edit, approval, or cancellation rights. |
| **End Customer** | None | None — receives stamped PDF & XML via email from the unified platform domain. | No portal login or WhatsApp access. |
| **Platform Superadmin** | None | Internal Django Admin only (tenant lifecycle, Banorte manual/Virtual Terminal reconciliation, DLQ monitoring, support escalations). | Internal operator only; isolated behind VPN/MFA and never exposed to tenants. |

---

## 4. Core Functional Requirements

### 4.1 Multi-Tenant React Web Portal (Self-Service Administration)
* **Organization & Fiscal Profile:** Configure legal name, RFC, tax regime (including **RESICO**), fiscal postal code, company logo, `Reply-To` email, and optional accounting CC email.
* **Pass-Through CSD & Carta Manifiesto Onboarding:** Secure upload of `.cer`, `.key`, and password validated strictly in memory (password accuracy, key-pair match, CSD vs. e.firma rejection, RFC match, expiration tracking) and forwarded directly to **Facturapi's Organizations API** with zero local retention of `.key` or password. Includes SAT **Carta Manifiesto** signing status and embedded/public signing link for live-stamping readiness.
* **Team Whitelist & 1-to-1 Supervision Hierarchy:** Register phone numbers and portal accounts with independent channel roles, enforcing a mandatory 1-to-1 Generator-to-Supervisor link per organization.
* **Frequent Customer Catalog:** Store recurring recipients (RFC, legal name, tax regime, postal code, email, internal account code, default payment form/CFDI use, credit terms, and custom attributes) with optional SAT fiscal validation via Facturapi.
* **Editable Line-Item Templates:** Admins pre-define frequently billed products/services mapped with SAT `ClaveProdServ`, `ClaveUnidad`, SKU, default description, default unit price, and Day-1 tax profiles (**IVA**, **RESICO 1.25% ISR retention**, and **IEPS**).

### 4.2 Company-Defined Invoice Fields (Database-Backed & Open Inputs)
Organization Admins can configure custom fields required on their company's invoices directly from the React portal:
* **Database Entity Bindings (`DB_ENTITY_FIELD`):** Auto-populate fields from allowlisted records the company already maintains in the database (e.g., customer internal code, credit days, default payment form/CFDI use, customer custom attributes, or item SKU), with optional user override during drafting.
* **Custom Database Catalogs (`DB_CATALOG_SELECT`):** Admins define reusable tenant catalogs in the database (e.g., Branches, Cost Centers, Projects, Sales Reps, Routes) and bind invoice fields to them—rendering as interactive lists in WhatsApp and searchable dropdowns in React.
* **Open Fields (`OPEN_FIELD`):** Define required or optional free-form fields (`TEXT`, `NUMBER`, `DATE`, `EMAIL`) captured during WhatsApp or web drafting (e.g., Purchase Order number, Delivery Reference, Vehicle Plate, Notes).
* **Fixed Defaults (`FIXED_DEFAULT`):** Automatically attach a static company-defined value to every invoice without prompting.
* **Configurable Output Targets:** Map each field to standard CFDI/Facturapi attributes (`series`, `external_id`, `payment_form`, `cfdi_use`, `conditions`, item `sku`), escaped `pdf_custom_section` (visible on the customer PDF), email metadata, and/or searchable internal metadata.

### 4.3 Omnichannel Invoice Creation (WhatsApp + React Web Portal)
* **Single Shared WhatsApp Number & Whitelist Gate:** Unregistered or deactivated numbers are dropped/rate-limited without starting a session. Single-org users bind automatically; multi-org users select their active company first.
* **Guided WhatsApp Drafting:** Interactive flow using native lists/buttons to select a frequent customer, choose and inline-edit Admin-defined line-item templates (description, quantity, unit price), complete ordered company-defined DB/open fields, choose payment metadata, and confirm a server-calculated tax summary (with global `cancel`/`restart` commands and session TTL expiration).
* **React Invoice Builder:** Full web drafting workflow sharing the exact same backend validation, tax math, editable templates, and dynamic custom fields—enhanced with live server-calculated tax previews, SAT customer checks, and **Facturapi live PDF previews** prior to submission.

### 4.4 Cross-Channel 1-to-1 Approval Workflow
* **Role-Based Routing:**
  * **Supervisor / Admin** submissions transition directly to `APPROVED` and enter the asynchronous stamping queue.
  * **Generator** submissions (whether drafted in WhatsApp or React) transition to `PENDING_APPROVAL` and notify **only their assigned 1-to-1 Supervisor**.
* **Multi-Channel Supervisor Resolution:** Supervisors receive a pre-approved Meta **WhatsApp Utility Template** (bypassing Meta's 24-hour session window) with **Approve** / **Reject** buttons, and can also resolve pending drafts in the **React Web Approval Queue**.
* **Atomic Resolution & Feedback:** Approvals execute atomically with database row locks so cross-channel double clicks never double-stamp; rejections capture an optional reason and notify the Generator.

### 4.5 Stamping, AWS Archival, Unified Email Delivery & Basic Cancellation
* **Asynchronous CFDI 4.0 Stamping:** AWS SQS workers submit idempotent requests to **Facturapi** supporting **IVA**, **RESICO 1.25% ISR retentions**, and **IEPS** from Day 1.
* **AWS S3 Archival:** Persist XML, PDF, and cancellation *acuses* in private encrypted S3 paths isolated per tenant (`tenants/{org_id}/invoices/{year}/{month}/{sat_uuid}.{xml,pdf}`), accessible via 60-second presigned URLs.
* **Unified Platform Email Delivery:** Dispatch PDF + XML via **AWS SES** from a single verified platform domain (`facturacion@facturatexto.com`) displaying the tenant's organization name and setting the tenant's configured email as `Reply-To` (plus optional accounting CC). Send WhatsApp confirmation back to the Generator and Supervisor.
* **Basic SAT Invoice Cancellation:** Organization Admins can cancel issued invoices from the React portal by selecting SAT cancellation motives (`01`–`04`, plus replacement UUID for `01`), tracking SAT recipient acceptance status when applicable, and archiving the official cancellation *acuse* in S3.

### 4.6 Hybrid Subscription & Banorte Billing
* **Monthly Subscription + Free Quota + Per-Call Overage:** Each organization subscribes to a monthly tier with an included free invoice allowance. Once exhausted, each subsequent stamped invoice accrues a per-call overage fee billed at cycle close.
* **Fair Metering Rule:** Only successfully stamped invoices (`sat_uuid` issued) consume quota or accrue overage charges; rejected drafts and failed stamping calls are never billed.
* **Banorte Comercio Electrónico (Payworks 2.0):** Lower-cost domestic acquiring gateway using Banorte's hosted checkout (*Ventana de Comercio Electrónico*) with **3D Secure** and **Cybersource** fraud screening plus card tokenization. Django manages subscription cycles, automated recurring/overage charges, dunning retries, `SUSPENDED` account enforcement, and Multicobros/Virtual Terminal reconciliation.

---

## 5. Non-Functional, Security & Testing Requirements

* **Cloud Infrastructure (AWS):** Provisioned via Terraform using CloudFront + S3 (React SPA), AWS WAF, ECS Fargate (API + Workers), RDS PostgreSQL 17 (Multi-AZ, KMS, forced TLS), SQS + DLQs, EventBridge Scheduler, private KMS-encrypted S3 fiscal bucket, SES, and Secrets Manager.
* **Defense-in-Depth Multi-Tenancy:** Shared Schema (`organization_id`) protected by both Python `contextvars` middleware and **PostgreSQL Row-Level Security (RLS)** via parameterized `set_config` under a restricted non-superuser `app_runtime` DB role.
* **Injection & Dynamic Field Security:** Zero raw SQL interpolation; zero dynamic `ALTER TABLE` DDL for custom fields; strict server-side allowlists for `DB_ENTITY_FIELD` paths; `google-re2` linear-time regex validation against ReDoS; mandatory HTML escaping for `pdf_custom_section` and email outputs; Argon2 password hashing; `HttpOnly`/`Secure`/`SameSite=Lax` session cookies + CSRF.
* **Transaction & Payment Integrity:** Server-authoritative financial calculations (never trusting client totals); HTTP `Idempotency-Key` headers; Meta HMAC-SHA256 signature verification and `wamid` deduplication; atomic `SELECT FOR UPDATE` locks on approvals, quota increments, and Banorte charges; zero storage of `.key` files or raw card PAN/CVV.
* **Comprehensive Testing & DevSecOps Gates:** Mandatory CI/CD enforcement combining unit tests (`>= 90%` overall, `100%` on tax/RLS/approval/billing/custom-field security), `Hypothesis` property/fuzz testing, negative SQLi/IDOR/RLS security suites, multithreaded cross-channel concurrency tests, LocalStack chaos/failure tests, OpenAPI contract checks, `Vitest` frontend tests, `Playwright` E2E journeys, SAST/SCA/IaC/container scans (`Bandit`, `Semgrep`, `gitleaks`, `pip-audit`, `Trivy`, `Checkov`), nightly `OWASP ZAP` DAST, and a pre-launch manual OWASP WSTG audit.

---

## 6. Confirmed Stakeholder Decisions Log

| # | Decision Area | Confirmed Choice |
| :--- | :--- | :--- |
| **1** | **Product Name** | **FacturaTexto** |
| **2** | **Invoicing Channels** | **Omnichannel:** Single shared WhatsApp Business number **and** React Web Portal Invoice Builder & Approval Queue. |
| **3** | **Invoicing Provider** | Multi-issuer API (**Facturapi**) with pass-through CSD onboarding + SAT *Carta Manifiesto*. |
| **4** | **Supervisor Routing** | **1-to-1 link:** Each Generator is linked to exactly one Supervisor per organization (across WhatsApp and Web). |
| **5** | **Line-Item Capture** | Admin-defined frequent **item templates** with inline user editing during drafting. |
| **6** | **Custom Invoice Fields** | Company-defined fields pulling from **database records/catalogs** (`DB_ENTITY_FIELD`, `DB_CATALOG_SELECT`, `FIXED_DEFAULT`) or **open inputs** (`OPEN_FIELD`). |
| **7** | **Day-1 Tax Scope** | Standard **IVA**, **RESICO** (1.25% ISR retention), and **IEPS** from Day 1. |
| **8** | **Invoice Cancellation** | **Basic SAT cancellation** (`01`–`04`) included in MVP via the React portal. |
| **9** | **Email Sender Domain** | **Single platform domain** via AWS SES (`facturacion@facturatexto.com`) with tenant display name and `Reply-To`. |
| **10** | **Billing & Payment Gateway** | **Monthly subscription** with included free invoice quota + **per-call overage**, processed via **Banorte Comercio Electrónico (Payworks 2.0)** for lower fees. |
| **11** | **Frontend & Cloud Stack** | **React + TypeScript** SPA + **Django 5.2 LTS / DRF** + **PostgreSQL 17** hosted on **AWS**. |
| **12** | **Security & QA Posture** | Hardened transaction/DB/SQLi security and multi-layer automated + adversarial testing across every phase. |

---

## 7. Scope Boundaries

| Dimension | In Scope (MVP / Release 1) | Out of Scope (Post-MVP / Future Releases) |
| :--- | :--- | :--- |
| **CFDI Operations** | CFDI 4.0 Income Invoices (`Ingreso`) + **Basic SAT Cancellation** (`01`–`04`) | Payment Complements (`REP`), Credit Notes (`Egreso`), Carta Porte, global invoices |
| **Tax Scope** | Standard **IVA**, **RESICO** (1.25% ISR retention), and **IEPS** | Multi-currency FX workflows, industry-specific XML addendas |
| **Invoicing Channels** | Single shared WhatsApp Business number + React Web Portal Invoice Builder & Approval Queue | Dedicated per-tenant WhatsApp numbers (Meta Embedded Signup), native mobile apps |
| **Data Capture UX** | Guided WhatsApp lists/buttons + React forms using editable templates, frequent customers, and company-defined DB/open fields | Voice-note / AI free-text parsing, photo-to-invoice OCR, WhatsApp Flows |
| **Email Delivery** | Single verified platform domain on AWS SES with tenant `Reply-To` | Custom per-tenant sender domains (automated DKIM/SPF provisioning) |
| **Payments & Billing** | Banorte Payworks 2.0 hosted checkout + tokenization, monthly subscription + quota + per-call overage, dunning | Multi-entity consolidated enterprise billing, reseller/white-label portals |
| **Invoicing Engine** | Facturapi multi-issuer API (pass-through CSD + *Carta Manifiesto*) | Raw direct PAC XML signing with self-hosted KMS `.key` custody |

---

## 8. Success Metrics (KPIs)

* **End-to-End Turnaround:** Median active drafting-to-delivery time under 3 minutes across both WhatsApp and React (excluding Supervisor wait time).
* **First-Attempt Stamping Rate:** Greater than 98% on approved drafts (validating pre-checks across IVA, RESICO, IEPS, and custom field mappings).
* **Self-Service Activation:** Percentage of newly onboarded organizations that upload a valid CSD, sign their *Carta Manifiesto*, configure at least one template/custom field, and issue their first live invoice without support intervention.
* **Security & Financial Integrity:** Zero cross-tenant data leaks, zero SQLi/XSS/PDF-injection findings, zero duplicate-stamped CFDIs, and 100% reconciliation accuracy across stamped invoices, `UsageLedger`, and Banorte settlement records.

---

## 9. External Dependencies & Commercial Prerequisites

Start these external approval tracks early (parallel to Phase 1) to avoid launch bottlenecks:

1. **Banorte Merchant Onboarding & Payworks Certification:** Requires a Banorte business checking account, RFC, 3 months of bank statements and tax filings, TLS certificate, and formal technical certification on Payworks 2.0 before live charges are enabled.
2. **Meta WhatsApp Business Verification & Templates:** Requires verified business documentation, approved Display Name (*FacturaTexto*), and pre-approved Meta Utility Templates for out-of-window Supervisor approval alerts.
3. **Facturapi Production Account & Tenant Carta Manifiesto:** Live organization API keys plus onboarding UX directing each tenant to complete their SAT *Carta Manifiesto* signature.
4. **AWS SES Production Access:** Exit SES Sandbox mode and verify DNS records (SPF, DKIM, DMARC) for the unified sending domain.