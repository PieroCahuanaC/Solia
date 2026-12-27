# Requirements Specification & BDD Acceptance Criteria — Solia

**Standards Reference:** ISO/IEC/IEEE 29148 (Verifiable Requirements), ISO/IEC 25010 (Quality Attributes), BDD (*Given-When-Then*)  
**Scope Version:** MVP v1.0 (Multi-RUC, PEN, 18% IGV, Cash Payment Only)

---

## 1. Functional Requirements (FR)

| ID | Module | Requirement Statement | Priority (MoSCoW) | Traceability |
| :--- | :--- | :--- | :--- | :--- |
| **FR-01** | Multi-RUC | The system shall allow an authenticated administrator to register and manage multiple RUC tenants, each with its own fiscal profile, active series (`F001`, `B001`, `FC01`, `BC01`), encrypted `.pfx` certificate, and secondary SOL credentials. | Must | SO-2 |
| **FR-02** | Tax Engine | The system shall deterministically calculate tax-exclusive unit value (up to 10 decimal places for UBL 2.1 precision), line extension, line IGV (18%), total taxable base (*Operaciones Gravadas*), total IGV, and payable total (rounded to 2 decimal places via `ROUND_HALF_UP`) in `PEN` using `decimal.Decimal`, defaulting to tax-inclusive input prices (`igv_included = true`) with an optional tax-exclusive mode (`igv_included = false`). | Must | SO-1 |
| **FR-03** | UBL & Signing | The system shall generate a valid UBL 2.1 XML document for *Factura* (`01`), *Boleta de Venta* (`03`), and *Nota de Crédito* (`07`), sign it using XMLDSig (`RSA-SHA256 / SHA-256`, Enveloped, C14N 1.0 via `signxml 5.x` per `ADR-0004`, subject to a SUNAT Production verification checkpoint) with the tenant's certificate, and extract the `DigestValue` hash. | Must | SO-1 |
| **FR-04** | SUNAT Gateway | The system shall package the signed XML into a compliant `.zip` file (`{RUC}-{TYPE}-{SERIES}-{CORRELATIVE}.zip`), transmit it synchronously via SOAP `sendBill` to SUNAT (Beta or Production), and parse the returned CDR XML (`ResponseCode`, description, and observations). | Must | SO-1 |
| **FR-05** | Numbering | The system shall assign sequential correlative numbers per `(tenant_id, document_type, series)` atomically inside a database transaction (`SELECT ... FOR UPDATE`) to prevent duplicate or skipped numbers under concurrent requests. | Must | SO-2 |
| **FR-06** | State & Recovery | The system shall track every receipt through an explicit state machine (`DRAFT -> SIGNING -> SENDING -> ACCEPTED \| REJECTED \| PENDING_VERIFICATION`) and provide a reconciliation action using SUNAT `getStatusCdr` for receipts stuck in `PENDING_VERIFICATION` due to network timeouts. | Must | SO-2 |
| **FR-07** | PDF & QR Gate | The system shall generate printable/shareable PDF receipts (80 mm thermal ticket and A4) embedding the official SUNAT QR string (`DigestValue`), strictly unlocking generation and download only when the receipt state is `ACCEPTED`. | Must | SO-2 |
| **FR-08** | Cancellations | The system shall allow users to void an `ACCEPTED` Factura or Boleta from the receipt history detail view (preserving a minimalist home UI) by issuing a linked *Nota de Crédito Electrónica* (`07`, reason code `01` — *Anulación de la operación*) referencing the original document series and correlative. | Must | SO-1, SO-2 |
| **FR-09** | AI Copilot (HITL) | The system shall accept natural language text or voice transcripts, extract a structured draft JSON via an LLM, enrich customer details via external RUC/DNI lookup, run the deterministic tax engine, and return an editable draft requiring explicit human confirmation prior to emission. | Must | SO-3 |
| **FR-10** | Manual Fallback & History | The system shall provide a mobile-first PWA featuring both the AI chat/voice flow and a fast manual issuance form, plus a filterable receipt history per RUC with status badges and 1-tap `wa.me` WhatsApp/Web Share PDF export without requiring sellers to save the customer as a phone contact. | Should | SO-3 |
| **FR-11** | Flexible Product Catalog | The system shall maintain an optional per-RUC product catalog storing canonical items with `suggested_price` and optional `min_price` (triggering a non-blocking soft UI warning when selling below minimum), allow per-sale price overrides without creating duplicate catalog entries, and support AI-assisted semantic matching and creation of new items. | Should | SO-2, SO-3 |

---

## 2. Non-Functional Requirements (NFR — ISO/IEC 25010)

| ID | ISO 25010 Attribute | Measurable Acceptance Criterion | Verification Method |
| :--- | :--- | :--- | :--- |
| **NFR-01** | Functional Accuracy | Tax calculations shall exhibit **0.00 PEN discrepancy** against SUNAT's UBL 2.1 validation rules across single-item, multi-item, and fractional-cent rounding edge cases. | White-box unit tests (`pytest`) + SUNAT Beta CDR `0` |
| **NFR-02** | Performance Efficiency | Deterministic draft calculation and local API endpoints (excluding external SUNAT/LLM latency) shall respond in **<= 300 ms** at p95 under 10 concurrent users. AI draft extraction target: **<= 4 seconds** end-to-end. | Load test (`k6`) |
| **NFR-03** | Reliability / Recoverability | **0% silent receipt loss** on simulated SOAP timeouts; every interrupted transmission transitions to `PENDING_VERIFICATION` and can be resolved idempotently via `getStatusCdr`. | Fault-injection integration tests |
| **NFR-04** | Security | Tenant `.pfx` files and SOL passwords shall be encrypted at rest (e.g., AES-256 / Fernet) and decrypted in memory only during signing/transmission. All API endpoints require authentication and strict tenant isolation (OWASP Top 10 baseline). | Security checklist + static analysis (`bandit` / OWASP ZAP) |
| **NFR-05** | Maintainability | Automated CI pipeline (`GitHub Actions`) shall enforce `ruff` linting, `mypy` strict type checking, and **>= 85% unit test coverage** on `src/billing/domain/`. | CI pipeline + `pytest-cov` |
| **NFR-06** | Usability (PWA) | A non-technical user shall be able to draft, review, and issue a standard Boleta or Factura from a mobile viewport in **<= 30 seconds** using the AI assistant (or <= 3 main interactions manually). | Acceptance test benchmark |

---

## 3. Critical Use Cases & BDD Acceptance Criteria

### UC-01: Deterministic Tax Calculation (Tax-Inclusive Input)
- **Covers:** FR-02, NFR-01
```gherkin
Feature: Deterministic 18% IGV Calculation in PEN

  Scenario: Calculate taxable base and IGV from tax-inclusive unit price
    Given a cash sale in PEN with standard 18% IGV
    And a line item of quantity 2 at 118.00 PEN per unit with igv_included = true
    When the deterministic tax engine calculates the receipt totals
    Then the unit value excluding IGV should be "100.00"
    And the total taxable base (op_gravada) should be "200.00"
    And the total IGV should be "36.00"
    And the payable total should be "236.00"

  Scenario: Handle repeating decimal rounding without cent mismatch
    Given a cash sale in PEN with standard 18% IGV
    And a line item of quantity 3 at 10.00 PEN per unit with igv_included = true
    When the deterministic tax engine calculates the receipt totals
    Then the payable total must equal "30.00"
    And op_gravada + total_igv must strictly equal "30.00"

  Scenario: Single-unit tax-inclusive item preserves high-precision UBL unit value
    Given a cash sale in PEN with standard 18% IGV
    And a line item of quantity 1 at 150.00 PEN per unit with igv_included = true
    When the deterministic tax engine calculates the receipt totals
    Then the unit value excluding IGV should be "127.1186440678"
    And the total taxable base (op_gravada) should be "127.12"
    And the total IGV should be "22.88"
    And the payable total should be "150.00"

  Scenario: Multi-unit tax-inclusive item prevents 2-decimal rounding drift
    Given a cash sale in PEN with standard 18% IGV
    And a line item of quantity 10 at 150.00 PEN per unit with igv_included = true
    When the deterministic tax engine calculates the receipt totals
    Then the unit value excluding IGV should be "127.1186440678"
    And the total taxable base (op_gravada) should be "1271.19"
    And the total IGV should be "228.81"
    And the payable total should be "1500.00"

  Scenario: Optional tax-exclusive input adds 18% IGV
    Given a cash sale in PEN with standard 18% IGV
    And a line item of quantity 1 at 150.00 PEN per unit with igv_included = false
    When the deterministic tax engine calculates the receipt totals
    Then the total taxable base (op_gravada) should be "150.00"
    And the total IGV should be "27.00"
    And the payable total should be "177.00"
```

### UC-02: Direct SUNAT Issuance & No-CDR, No-PDF Gate
- **Covers:** FR-03, FR-04, FR-07
```gherkin
Feature: Direct SUNAT Receipt Issuance and PDF Release Gate

  Scenario: Successful issuance against SUNAT Beta
    Given a confirmed draft Factura for an active RUC tenant with a valid certificate
    When the user clicks "Confirm & Issue"
    Then the system locks the next correlative atomically
    And generates and signs the UBL 2.1 XML
    And sends the zipped XML to SUNAT sendBill
    When SUNAT returns a CDR with ResponseCode "0"
    Then the receipt status transitions to "ACCEPTED"
    And the signed XML and CDR XML are durably stored
    And the PDF with official QR code becomes available for download and sharing

  Scenario: SUNAT rejects an invalid receipt
    Given a confirmed draft Factura with an invalid customer RUC rejected by SUNAT
    When SUNAT returns a SOAP Fault or non-zero CDR ResponseCode
    Then the receipt status transitions to "REJECTED" with the exact SUNAT error code stored
    And PDF generation and download remain strictly blocked
```

### UC-03: Concurrent Atomic Correlative Numbering
- **Covers:** FR-05
```gherkin
Feature: Atomic Multi-RUC Sequential Numbering

  Scenario: Two simultaneous emissions on the same RUC and series
    Given tenant RUC "20123456789" has series "F001" with current correlative 10
    When two users submit confirmed invoices for series "F001" at the exact same millisecond
    Then the database transaction serializes the sequence updates
    And one receipt receives "F001-11" and the other receives "F001-12"
    And zero duplicate correlative collisions occur
```

### UC-04: Network Timeout Recovery (getStatusCdr)
- **Covers:** FR-06, NFR-03
```gherkin
Feature: SUNAT Timeout Handling and Reconciliation

  Scenario: SOAP timeout after sending receipt to SUNAT
    Given a receipt is in status "SENDING"
    When the SUNAT SOAP endpoint times out before returning a response
    Then the receipt status transitions to "PENDING_VERIFICATION"
    And the PDF remains locked
    When the reconciliation check calls SUNAT getStatusCdr for that receipt
    And SUNAT confirms the CDR with ResponseCode "0"
    Then the system stores the recovered CDR
    And transitions the receipt status to "ACCEPTED"
```

### UC-05: AI-Assisted Drafting with Mandatory HITL Confirmation
- **Covers:** FR-09, NFR-06
```gherkin
Feature: Natural Language Drafting with Human-in-the-Loop

  Scenario: Complete natural language prompt produces editable draft
    Given an authenticated user operating under an active RUC tenant
    When the user submits "Factura al RUC 20601234567 por 2 mesas de melamina a 420 soles cada una con IGV"
    Then the AI adapter returns structured intent JSON without computing final totals
    And the backend enriches the legal name and fiscal address for RUC "20601234567"
    And the deterministic tax engine calculates op_gravada, IGV, and payable total
    And the UI displays an editable draft card in status "DRAFT"
    And NO request is sent to SUNAT until the user explicitly confirms

  Scenario: Incomplete prompt asks for missing mandatory field
    Given an authenticated user operating under an active RUC tenant
    When the user submits "Factura por 1 silla a 250 soles" without providing a customer RUC
    Then the draft response lists "customer_ruc" in missing_fields
    And the UI prompts the user to supply the 11-digit RUC before enabling confirmation
```

### UC-06: Receipt Voiding via Credit Note (07)
- **Covers:** FR-08
```gherkin
Feature: Full Cancellation via Electronic Credit Note

  Scenario: Void an accepted Factura
    Given an existing Factura "F001-15" in status "ACCEPTED"
    When the user initiates a full cancellation with reason "Anulación de la operación"
    Then the system creates a Credit Note ("FC01", type "07", reason code "01") mirroring the original amounts
    And submits it to SUNAT sendBill
    When SUNAT returns CDR ResponseCode "0"
    Then the Credit Note transitions to "ACCEPTED" and links to "F001-15"
```

### UC-07: Boleta DNI Threshold & Anti-Duplicate Price Override
- **Covers:** FR-02, FR-11
```gherkin
Feature: Boleta Customer Identification Threshold and Anti-Duplicate Catalog Pricing

  Scenario: Enforce 700.00 PEN DNI threshold on Boleta de Venta (03)
    Given an active RUC tenant issuing a Boleta de Venta ("B001")
    When the payable total is "699.99" PEN with anonymous customer ("-", "CLIENTE VARIOS")
    Then the domain model accepts the Boleta draft for emission
    When the payable total is "700.00" PEN with anonymous customer ("-", "CLIENTE VARIOS")
    Then the domain model rejects the draft with a validation error requiring a valid 8-digit DNI or 11-digit RUC

  Scenario: Negotiated sale price overrides catalog price without duplicating item
    Given a per-RUC catalog item "Silla ergonomica" with suggested_price "150.00" PEN and min_price "130.00" PEN
    When a seller drafts a receipt for "Silla ergonomica" at a negotiated unit price of "125.00" PEN
    Then the UI displays a non-blocking soft warning that the price is below min_price
    And the receipt calculates totals deterministically using "125.00" PEN
    And zero duplicate catalog entries are created
```
