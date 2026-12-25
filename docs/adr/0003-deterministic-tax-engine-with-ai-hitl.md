# ADR-0003: Deterministic Tax Engine with AI Structured Outputs & Mandatory HITL

- **Status:** Accepted
- **Date:** 2026-12-24
- **Deciders:** Piero Cahuana

## Context and Problem Statement

Solia uses an AI assistant to convert natural language text or voice transcripts into electronic receipt drafts, removing the UX friction of manual forms. However, LLMs are probabilistic and prone to arithmetic and rounding errors. Under Peruvian tax law, submitting an incorrect receipt creates legal and accounting liabilities, and SUNAT strictly validates IGV rounding tolerances. Additionally, customer DNI/names are protected under Law No. 29733.

## Decision Drivers

- **Zero arithmetic hallucinations** on unit values, IGV (18%), and document totals.
- **Strict legal accountability:** No receipt may ever be signed or sent to SUNAT without explicit human approval.
- **Regulatory compliance:** Adherence to Law No. 29733 (data minimization and zero-training LLM API tiers) and SUNAT's No-CDR, No-PDF integrity principle.

## Considered Options

1. **Manual form only (no AI)**
2. **Autonomous AI Agent (calculates totals and emits directly to SUNAT)**
3. **AI Intent Extraction (Structured Outputs) + Deterministic Python `Decimal` Engine + Mandatory HITL Confirmation**

## Decision Outcome

**Chosen option:** **Option 3 — Deterministic Tax Engine with AI Structured Outputs & Mandatory HITL.**

1. **Narrow AI Responsibility:** The LLM receives natural language/transcribed audio and returns strictly schema-validated JSON (*Structured Outputs*) containing intent fields only: document type (`01`/`03`), customer ID (`RUC`/`DNI`), line items (description, quantity, raw unit price, `igv_included` flag), and a `missing_fields` array.
2. **Deterministic Calculation:** Python's `decimal.Decimal` with `ROUND_HALF_UP` computes all tax-exclusive unit values, line IGV, subtotal, and payable total. Floating-point (`float`) arithmetic is forbidden in the domain layer.
3. **Mandatory Human-in-the-Loop (HITL):** The UI renders an editable draft card showing the enriched customer data (from RUC/DNI lookup) and exact calculated totals. Transmission to SUNAT occurs **only** after the user explicitly clicks *Confirm & Issue*.
4. **No-CDR, No-PDF Gate:** Customer-facing PDFs and QR codes are unlocked only after SUNAT returns an accepted CDR (`ResponseCode 0`).

### Consequences & Trade-offs

- **Positive:** Eliminates AI math errors and accidental legal emissions; maintains a fast 1-step confirmation UX; minimizes sensitive payload exposure by restricting LLM usage to zero-training commercial API endpoints.
- **Negative:** Requires one explicit human confirmation step and a fallback manual form when the LLM API is unavailable or slow.
- **Mitigation:** The manual quick-issue form shares the exact same deterministic backend endpoint, guaranteeing 100% operational continuity even if the AI provider experiences downtime.
