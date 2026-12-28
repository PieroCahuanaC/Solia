# ADR-0007: HITL AI Drafting (Gemini Primary + Swappable Groq), Local-Cache-First Identity Lookup & Emprender SUNAT A4 Default PDF

- **Status:** Accepted
- **Date:** 2026-12-27
- **Deciders:** Piero Cahuana

## Context and Problem Statement

Increment 3A introduces natural-language receipt drafting for Peruvian MYPES alongside DNI/RUC customer enrichment and refined customer-facing PDF receipts. Three architectural choices require explicit boundaries:

1. **AI Provider Lock-in & Hallucination Risk:** Sellers write colloquial Peruvian Spanish (*"boleta por 1 cómoda a 360 y 2 sillas a 55"*). Relying on an LLM for IGV math, correlatives, or SUNAT transmission creates severe tax-compliance risk, and hardcoding a single vendor creates fragility if model pricing or latency shifts.
2. **External RENIEC/SUNAT Lookup Costs & Reliability:** Third-party Peruvian DNI/RUC APIs (such as Decolecta) have rate limits, per-query costs, and occasional downtime; blocking invoice creation when a lookup API times out would halt store sales.
3. **Customer-Facing PDF Expectations:** Peruvian buyers and accountants expect the familiar black-and-white **Emprender SUNAT A4** layout (with tax-exclusive `Valor Unitario`, `Importe` summing to `Op. Gravada`, `DD/MM/YYYY` date, `SON:` legal words, and embedded SUNAT QR) by default when receiving WhatsApp PDFs, while thermal printers still need an optional clean 80mm ticket.

## Decision Drivers

- **Zero AI tax hallucinations (ADR-0003):** LLMs must only emit schema-validated intent JSON; all totals, IGV, and SUNAT readiness checks stay in `src/solia/domain/`.
- **Vendor replaceability:** Swapping between Google Gemini and Groq requires changing only `LLM_PROVIDER` in `.env`.
- **Resilience & cost minimization:** Repeat customers should resolve instantaneously from Solia's own PostgreSQL receipt history before hitting any external HTTP endpoint.
- **Zero visual typography glitches:** Clean Latin-1 normalization ensures Spanish accents render accurately and typographic Unicode symbols (e.g., em-dash `—`) never degrade to `?`.

## Considered Options

### AI Drafting Provider
1. **Single hardcoded OpenAI/LangChain agent with tool calling to SUNAT.**
2. **Strict Hexagonal `AiDraftingPort` with `GeminiAiDrafter` (`google-genai` native Structured Outputs) as primary and lightweight REST `GroqAiDrafter` as swappable secondary, strictly returning an editable `ReceiptDraftPreview` (HITL).**

### Customer DNI/RUC Enrichment
1. **Call Decolecta on every request and fail if unavailable.**
2. **Local-cache-first `LookupCustomerIdentityUseCase` querying tenant `receipts` history first (`source="local_cache"`), falling back to `DecolectaIdentityLookup` (4s timeout), and returning `found=false` gracefully for manual entry when unavailable.**

### Default PDF Layout
1. **80mm thermal ticket default.**
2. **Emprender SUNAT Classic A4 default (`PdfFormat.A4`), keeping `80mm` as an explicit format option.**

## Decision Outcome

**Chosen options:**
1. **`GeminiAiDrafter` (primary) + `GroqAiDrafter` (optional) behind `AiDraftingPort`:** Both parse numbers via exact string-to-`Decimal` conversion (zero `float`), validate `matched_product_id` against the tenant's real catalog (discarding hallucinated UUIDs), compute soft `min_price` warnings via `evaluate_sale_price`, and calculate exact totals through `build_draft_preview` + `calculate_receipt_totals`. `/draft-from-text` never writes to `receipts`, never allocates correlatives, and never calls SUNAT.
2. **Local-cache-first `LookupCustomerIdentityUseCase` + `DecolectaIdentityLookup`:** Minimizes external API quota usage and guarantees 100% issuance continuity even if `IDENTITY_API_TOKEN` is unset or Decolecta experiences downtime.
3. **Emprender SUNAT A4 Default PDF + Fixed 80mm Ticket:** `PdfFormat.A4` is now the default across `PdfGeneratorPort`, `FpdfReceiptRenderer`, `/pdf`, and `/share-link`, with `_normalize_pdf_text` eliminating `?` artifacts and multi-line row height calculation preventing column overlaps.

### Consequences & Trade-offs

- **Positive:**
  - Zero vendor lock-in for LLMs (`GEMINI_MODEL` and `LLM_PROVIDER` are pure env config).
  - App startup and all non-AI endpoints remain 100% functional when no LLM key is configured (`/draft-from-text` returns a clear HTTP `503`).
  - Repeat DNI/RUC lookups execute in milliseconds with zero external cost.
  - Emprender SUNAT A4 PDFs align immediately with Peruvian buyer and accountant expectations.
- **Negative / Trade-offs:**
  - Cached customer legal names reflect the latest issued receipt for that tenant; if a company changes its registered *Razón Social* at SUNAT, the seller can edit the draft field manually (which refreshes the local cache upon next emission).
