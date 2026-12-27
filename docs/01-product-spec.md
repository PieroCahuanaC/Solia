# Product Specification — Solia

**Status:** Active — Increment 1 Complete (SUNAT Beta Verified)  
**Target Domain:** Electronic Invoicing & AI-Assisted Billing (Peru / SUNAT)  
**Architecture Model:** Multi-RUC Modular Monolith (Hexagonal Architecture)  

---

## 1. Context & Problem Statement

Historically, micro and small enterprises (MYPES) in Peru relied on paper-based receipts to record sales and manage their accounting. To modernize tax compliance, Peru's National Tax Administration (**SUNAT**) mandated electronic invoicing and launched **Emprender SUNAT**, a free mobile application designed to simplify receipt issuance.

While early versions reduced manual paperwork, the platform has become a frequent source of operational friction due to recurring bugs, slow navigation, and rigid multi-step forms that are difficult for non-technical business owners to operate during busy sales hours. Because Emprender SUNAT requires entering tax-exclusive unit values, small business owners frequently rely on external "IGV calculator" apps to manually divide final prices by 1.18—a slow workaround that introduces cent-level rounding discrepancies on multi-unit sales (e.g., 10 units at S/ 150.00 rounding to S/ 1,500.02 instead of S/ 1,500.00). Furthermore, Emprender SUNAT forces upfront product registration with fixed tax-exclusive prices, causing hundreds of duplicate catalog entries whenever sellers negotiate prices (*regateo*) or encounter 1-cent rounding differences, and sharing PDF receipts forces sellers to manually save each customer's phone number as a temporary WhatsApp contact before sending the file. In addition, entrepreneurs who manage multiple tax IDs (**multi-RUC**) must constantly log out and switch accounts across businesses. Commercial third-party SaaS platforms (PSEs) offer smoother interfaces, but they charge recurring monthly fees per RUC, creating a persistent cost barrier for small businesses.

---

## 2. Project Objectives

### General Objective
Design and implement **Solia**, a multi-RUC electronic invoicing platform with direct SUNAT integration and an AI-assisted Human-in-the-Loop (HITL) workflow that enables small business owners in Peru to issue compliant electronic receipts rapidly and reliably without third-party SaaS fees.

### Specific Objectives
- **SO-1 (Deterministic Tax & SUNAT Engine):** Implement a pure-Python UBL 2.1 XML generator, XMLDSig digital signer, and SOAP client that achieves `ResponseCode 0` (Accepted) against SUNAT Beta for standard taxable receipts (18% IGV in PEN).
- **SO-2 (Multi-RUC Persistence & Reliability):** Design a multi-tenant relational data model with atomic sequential numbering, automated PDF/QR generation, and timeout recovery (`getStatusCdr`) to prevent lost, skipped, or duplicated receipts.
- **SO-3 (AI Drafting Copilot with HITL):** Build an intuitive mobile-first PWA featuring natural language and speech-to-draft extraction that generates editable invoice drafts requiring explicit human confirmation prior to SUNAT transmission.
- **SO-4 (Quality Assurance & Verification):** Validate system reliability through automated unit, integration, and BDD tests, targeting at least 85% code coverage across the deterministic tax calculation and state-machine domain modules.

---

## 3. Scope (MVP v1.0)

### In Scope
- **Multi-RUC Tenant Management:** Independent configuration per RUC, including company fiscal profile, document series (e.g., `F001`, `B001`), secondary SOL credentials, and dedicated digital certificates (`.pfx`).
- **Core Electronic Documents:**
  - *Factura Electrónica* (Document Type `01` — B2B transactions with an 11-digit RUC).
  - *Boleta de Venta Electrónica* (Document Type `03` — B2C transactions where customer DNI is optional below `S/ 700.00`, defaulting to anonymous consumer `-`, and mandatory at `S/ 700.00` or above with a valid 8-digit DNI or 11-digit RUC).
  - *Nota de Crédito Electrónica* (Document Type `07` — full cancellation/voiding of accepted receipts, triggered via a discreet "Void" action inside receipt history rather than cluttering the main screen).
- **Tax & Currency Rules:** Standard taxable operations (*Operaciones Gravadas*) subject to 18% IGV, denominated in Peruvian Soles (`PEN`), for immediate/cash payments (*al contado*). Solia defaults to tax-inclusive pricing (`igv_included = true`) while offering an optional tax-exclusive (`+ IGV`) toggle, computing internal tax-exclusive unit values with up to 10 decimal places for UBL 2.1 compliance so invoice totals match the exact amount charged.
- **Flexible Anti-Duplicate Product Catalog:** Optional at the point of sale (never blocks free-text issuance). Stores canonical per-RUC items with `suggested_price` and optional `min_price` (displaying a non-blocking soft warning for new sellers when selling below minimum), decouples the per-sale unit price from the catalog price so price negotiation (*regateo*) never creates duplicate entries, and supports AI-assisted lookup and item creation.
- **Direct SUNAT Integration (`SEE del Contribuyente`):** Pure-Python UBL 2.1 XML generation, XMLDSig signing, ZIP packaging, SOAP `sendBill` submission, CDR parsing, and `getStatusCdr` reconciliation for network timeouts.
- **AI-Assisted Drafting (HITL):** Chat and voice input translated via LLM *Structured Outputs* into a validated JSON draft, enriched with external RUC/DNI lookup and calculated deterministically by Python before human review.
- **Document Output & Delivery:** Generation of printable/shareable PDFs (80 mm thermal ticket and A4 formats) embedding the official SUNAT QR code (`DigestValue`), released only after CDR acceptance, with 1-tap WhatsApp sharing (`wa.me` deep link carrying a secure PDF URL) without requiring sellers to save the customer as a phone contact.
- **Mobile-First PWA (Minimalist UX):** Installable web interface whose home screen exposes only Boleta, Factura, and the AI drafting assistant (keeping Credit Notes tucked inside receipt history), plus a fast manual fallback form and filterable receipt history with real-time status tracking.

### Out of Scope (Non-Goals for v1.0)
- **Special Tax Regimes:** *Detracciones*, *percepciones*, *retenciones*, exonerated/unaffected items, free transfers (*transferencias gratuitas*), and item-level or global discounts — deferred to keep v1.0 tax logic focused and verifiable.
- **Foreign Currencies & Credit Installments:** Multi-currency invoicing (e.g., USD) and installment payment schedules (*pago al crédito con cuotas*).
- **Electronic Dispatch Guides (`GRE`):** Shipping guides require SUNAT's separate REST/OAuth2 API and transport catalogs; excluded from v1.0.
- **Daily Summaries & Void Communications (`sendSummary`):** Asynchronous batch ticket workflows for legacy boleta summaries are deferred in favor of direct individual issuance and Credit Notes.
- **Native Mobile Applications:** No separate iOS/Android binaries; cross-device mobile access is delivered via PWA.
- **PSE / OSE Certification:** Solia operates strictly as software under the taxpayer's own emission scheme (*SEE del Contribuyente*) and does not act as a SUNAT-authorized intermediary.
- **v1.1 Backlog (Deferred Post-MVP):** Fully automated server-side PDF delivery via **WhatsApp Cloud API (Meta)** and historical sales synchronization from **FacturaTotal (SIRE)** are intentionally deferred to v1.1.

---

## 4. Constraints & Regulatory Compliance

- **Data Privacy (Peru — Law No. 29733 & D.S. 016-2024-JUS):** Customer names, DNI numbers, and fiscal addresses constitute protected personal data. Solia enforces encryption in transit (HTTPS/TLS), encrypts tenant secrets (`.pfx` certificates and secondary SOL passwords) at rest, minimizes PII sent to external LLM endpoints, and requires commercial/API LLM tiers with zero data-training guarantees.
- **Tax & Legal Responsibility:** Under SUNAT regulations, legal liability for issued receipts rests solely with the registered taxpayer. Accordingly, the AI layer is strictly limited to intent extraction; it **never** computes monetary totals, modifies XML structures, or transmits documents autonomously. Explicit human confirmation is mandatory before every submission.
- **No-CDR, No-PDF Rule:** To prevent issuing legally invalid receipts to customers, the system withholds PDF generation and sharing until SUNAT returns a verifiable accepted CDR (`ResponseCode 0`).
- **Artifact Retention:** Signed XML files and SUNAT CDR responses must be durably stored per tenant to comply with statutory electronic record-keeping obligations.
- **Public Repository Hygiene:** Because this project is maintained as a public engineering portfolio, all secrets, `.pfx` certificates, SOL credentials, and real taxpayer XML/CDR artifacts are strictly excluded via `.gitignore` and environment-based configuration.

---

## 5. Future Ecosystem Integration

Solia is built as a standalone, decoupled repository for independent testing and portfolio demonstration. Its multi-RUC architecture and domain boundaries are intentionally designed to integrate cleanly with **FacturaTotal** (an existing SIRE-based real-time sales monitoring and duplicate-receipt detection platform), closing the loop between pre-emission validation, direct issuance, and post-emission SUNAT reconciliation.

---

## 6. Domain Glossary

| Term | Definition |
| :--- | :--- |
| **SUNAT** | *Superintendencia Nacional de Aduanas y de Administración Tributaria* — Peru's national tax and customs authority. |
| **RUC**