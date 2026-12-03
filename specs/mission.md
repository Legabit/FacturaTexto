# FacturaTexto — Project Mission & Architectural Constitution

## 1. Mission Statement

**FacturaTexto** enables Mexican SMBs and accounting teams to draft, approve, stamp, archive, and cancel SAT CFDI 4.0 invoices seamlessly across **WhatsApp** and a **Self-Service Web Portal**, backed by strict multi-tenant fiscal governance, customizable company invoice fields, and automated cloud delivery.

## 2. Problem & Core Solution

Operational teams routinely request invoices over informal WhatsApp chats while accounting teams manually re-key data into fiscal portals, creating transcription errors, billing delays, and weak approval oversight. Meanwhile, companies often need operational data attached to every invoice (purchase orders, branch codes, sales reps, project IDs, or client-specific references) that rigid invoicing tools fail to capture.

**FacturaTexto** solves this through two synchronized interfaces over a single authoritative Django domain engine:

1. **Centralized WhatsApp Bot (Single Shared Number):** Whitelisted employees draft invoices through a guided conversational flow using Admin-defined editable line-item templates and company-configured invoice fields. Generators submit drafts exclusively to their assigned 1-to-1 Supervisor for one-tap approval; Supervisors can draft and stamp directly.
2. **Self-Service Multi-Tenant React Web Portal:** Each subscribing organization configures its fiscal profile, uploads Digital Seal Certificates (`.cer` / `.key`) and completes its SAT *Carta Manifiesto*, manages whitelisted users and 1-to-1 supervision links, configures editable templates, frequent customers, and **custom database-backed or open invoice fields**, drafts and approves invoices with live tax/PDF previews, downloads archived XML/PDFs, tracks metered usage, and executes basic SAT invoice cancellations.

## 3. Users & Governance Roles

A single user identity (email + normalized E.164 phone number) may belong to multiple organizations with independent Web Portal and WhatsApp roles per organization.

| Role | WhatsApp Capabilities | React Web Portal Capabilities | Hard Constraints |
| :--- | :--- | :--- | :--- |
| **Organization Admin** | Optional (`SUPERVISOR`, `GENERATOR`, or `NONE`). | Full setup (fiscal profile, CSD & Carta Manifiesto, team whitelist, 1-to-1 links, item templates, customer catalog, **custom field & catalog definitions**, billing), invoice repository, basic cancellations, **direct invoice creation & stamping**, and approval queue oversight. | Strictly isolated to assigned organization(s). |
| **Supervisor** | Draft & stamp directly; approve or reject drafts from assigned Generators. | **Draft & stamp directly**; **approve/reject pending drafts** from assigned Generators via Web Approval Queue; download XML/PDF. | Cannot be deactivated while active Generators remain linked without reassignment. |
| **Generator** | Draft from editable templates & custom fields; submit to assigned Supervisor. | *(When granted `portal_role = GENERATOR`)* **Draft invoices in React** using the same templates & custom fields; submissions route to their assigned 1-to-1 Supervisor. | Linked to **exactly one** Supervisor per organization (across both channels); cannot stamp directly. |
| **Viewer** | `NONE` | Read-only access to invoice repository and XML/PDF downloads. | No write, draft, or approval actions. |
| **End Customer** | None | None — receives stamped PDF & XML via email from the unified platform domain. | No portal or bot access. |
| **Platform Superadmin** | None | Internal Django Admin only (tenant lifecycle, billing reconciliation, DLQ monitoring, escalations). | Internal operator only; never exposed to tenants. |

## 4. Company-Defined Invoice Fields (Database-Backed & Open Inputs)

Every organization can define the additional or pre-filled fields required for its own invoices in the React Web Portal without code changes or schema alterations:

* **Database Entity Field Bindings (`DB_ENTITY_FIELD`):** Pull values automatically from safe, allowlisted database fields the company already maintains (e.g., `Customer` attributes such as internal account code, credit terms, default payment form, or default CFDI use; `ItemTemplate` defaults; or `Organization` defaults), optionally permitting user confirmation/override during drafting.
* **Database Catalog Pickers (`DB_CATALOG_SELECT`):** Let admins create reusable tenant catalogs in the database (e.g., Branches, Cost Centers, Sales Reps, Projects, Routes) and bind an invoice field to that catalog—rendering as an interactive WhatsApp list and a searchable React dropdown.
* **Open Fields (`OPEN_FIELD`):** Allow admins to define free-form required or optional inputs (`OPEN_TEXT`, `OPEN_NUMBER`, `OPEN_DATE`, `OPEN_EMAIL`) captured directly during the WhatsApp flow or React Invoice Builder (e.g., Purchase Order number, Delivery Reference, Vehicle Plate, Custom Notes).
* **Fixed Defaults (`FIXED_DEFAULT`):** Automatically attach a company-defined database value to every invoice without prompting the user.
* **Configurable Output Mapping:** Each field maps to a standard CFDI/Facturapi attribute (e.g., `series`, `external_id`, `payment_form`, `cfdi_use`, `conditions`, item `sku`), Facturapi's escaped `pdf_custom_section` (printed visibly on the customer PDF), AWS SES email metadata, and/or searchable internal `JSONB` metadata for reporting.

## 5. Non-Negotiable Architectural Invariants

1. **Defense-in-Depth Multi-Tenancy:** Shared Schema (`organization_id`) enforced simultaneously via Python `contextvars` at the application layer and **PostgreSQL Row-Level Security (RLS)** at the database layer using parameterized `set_config`. S3 keys and SQS payloads always carry `organization_id`.
2. **Single-Source Omnichannel Governance:** WhatsApp and the React Web Portal are thin interfaces over the exact same backend services (`InvoiceDraftService`, `ApprovalRoutingService`, `CustomFieldEngine`, `TaxCalculatorService`). Both channels enforce identical validations, 1-to-1 approval routing, and cross-channel concurrency locks, recording `source_channel` and `resolution_channel` on every draft.
3. **Zero Custody of Private Fiscal Keys & Raw Card Data:** Tenant CSD `.key` files/passwords are validated strictly in memory and forwarded via pass-through to Facturapi's Organizations API; customer payment cards are captured exclusively via Banorte's hosted *Ventana de Comercio Electrónico* / tokenization flow. Neither private fiscal keys nor raw PAN/CVV numbers ever touch disk, database, or logs.
4. **Sub-3-Second Webhook Ingestion:** Meta WhatsApp webhooks are verified (HMAC-SHA256), deduplicated by `wamid`, persisted, and enqueued asynchronously in under 3 seconds.
5. **Strict Idempotency Across Stamping & Billing:** Duplicate webhooks, concurrent cross-channel approval clicks, HTTP retries, or overlapping billing jobs must never cause duplicate SAT stamping, double-counted quota usage, or duplicate Banorte charges.
6. **Day-1 Mexican Fiscal Fidelity:** Support CFDI 4.0 `Ingreso` invoices with standard **IVA**, **RESICO** (1.25% ISR retention), and **IEPS** from Day 1, plus basic SAT cancellation (`01`–`04`) with archived acknowledgments (*acuses*).
7. **Fair Hybrid Metering:** Organizations pay a monthly subscription with an included free invoice quota, followed by per-call overage charges via Banorte. Only successfully stamped invoices (`sat_uuid` issued) consume quota or accrue overage; rejected drafts and failed API calls are never billed.
8. **Zero Dynamic DDL for Custom Fields:** Company-defined fields are metadata-driven and stored in schema-validated `JSONB` with strict allowlists—never executing dynamic `ALTER TABLE` statements or raw SQL interpolation.

## 6. MVP Scope Boundaries

* **In Scope (Release 1):** Single shared WhatsApp Business number; omnichannel invoice creation & approval (WhatsApp + React Web Portal); pass-through CSD onboarding + *Carta Manifiesto* to Facturapi; 1-to-1 Generator-to-Supervisor routing via Meta Utility Templates and Web Approval Queue; editable Admin-defined line-item templates; frequent customer catalog; **company-defined DB-backed & open invoice fields**; IVA, RESICO, and IEPS support; async S3 archival and unified-domain AWS SES delivery; basic SAT invoice cancellation; monthly subscription + per-call overage billing via Banorte Payworks 2.0.
* **Out of Scope (Post-MVP):** Dedicated per-tenant WhatsApp numbers (Meta Embedded Signup); Payment Complements (`REP`), Credit Notes (`Egreso`), and Carta Porte; voice-note/OCR invoice parsing; custom per-tenant email sender domains (DKIM/SPF); direct raw PAC XML signing with self-hosted KMS `.key` custody; third-party ERP integrations.

## 7. Success Metrics

* **Median Active Turnaround:** Under 3 minutes from draft initiation (WhatsApp or Web) to customer email delivery (excluding Supervisor wait time).
* **First-Attempt Stamping Rate:** Greater than 98% on approved drafts.
* **Security & Financial Integrity:** Zero cross-tenant data leaks, zero SQL/XSS/PDF-injection escapes, zero duplicate-stamped CFDIs, and 100% parity between stamped invoices, usage ledgers, and Banorte charges.