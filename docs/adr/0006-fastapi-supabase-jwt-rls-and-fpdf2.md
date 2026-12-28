# ADR-0006: FastAPI Presentation, Supabase Auth JWT + RLS Lockdown, Signed PDF Share Links & Pure-Python `fpdf2`

- **Status:** Accepted
- **Date:** 2026-12-27
- **Deciders:** Piero Cahuana

## Context and Problem Statement

Increment 2B exposes Solia's multi-RUC invoicing engine over an HTTP REST API for the upcoming mobile-first PWA and generates customer-facing 80mm thermal ticket and A4 PDF receipts containing the official SUNAT QR code. Three architectural risks must be addressed cleanly:

1. **Supabase Data API Exposure:** Supabase exposes all tables in the `public` schema through PostgREST by default unless PostgreSQL Row-Level Security (RLS) is enabled. Because Solia routes all client traffic exclusively through FastAPI, leaving `public` tables without RLS risks unintended anon/authenticated direct reads or writes.
2. **Authentication & Unauthenticated Customer PDF Sharing:** Sellers authenticate via Supabase Auth JWTs, while end-customers receiving a WhatsApp receipt link do not have Solia accounts—yet the `sunat-artifacts` Storage bucket must remain strictly private.
3. **Cross-Platform PDF Generation:** HTML-to-PDF engines like WeasyPrint require native OS C libraries (Cairo, Pango, GObject), creating fragile local setups on Windows and bloated Docker images.

## Decision Drivers

- **Defense-in-depth (OWASP A01 / A02):** Lock down direct PostgREST access while validating every API request with cryptographic JWT verification.
- **Zero-friction customer PDF delivery:** Support 1-tap `wa.me` WhatsApp PDF sharing without saving contacts and without making object storage public.
- **Pure-Python portability:** Single `pip install` working identically on Windows, Linux CI, and minimal containers.
- **No-CDR, No-PDF compliance:** Enforce the acceptance gate centrally in domain QR generation and at every PDF/share endpoint.

## Considered Options

### Database Access Boundary
1. **Rely on Supabase API keys without enabling RLS.**
2. **Enable PostgreSQL RLS on all 6 `public` tables with zero public policies (`0002_enable_rls_lockdown`), routing all access exclusively through FastAPI's server-side PostgreSQL role.**

### API Authentication & Public PDF Sharing
1. **Make the `sunat-artifacts` bucket public so WhatsApp links point directly to Supabase Storage.**
2. **Verify Supabase Auth JWTs in FastAPI via JWKS (`PyJWT`, ES256/RS256 primary + optional HS256 fallback) AND serve customer PDFs through stateless HMAC-SHA256 expiring share URLs (`/api/v1/public/receipts/{token}/pdf`).**

### PDF Generation Engine
1. **WeasyPrint (HTML/CSS -> PDF, requires Cairo/Pango/GTK native libraries).**
2. **Playwright / headless Chromium (heavy memory footprint).**
3. **Pure-Python `fpdf2` + `qrcode[pil]` behind `PdfGeneratorPort`.**

## Decision Outcome

**Chosen options:**
1. **RLS Lockdown (`0002_enable_rls_lockdown`):** Enables `ROW LEVEL SECURITY` on `companies`, `document_series`, `products`, `receipts`, `receipt_items`, and `alembic_version` with zero public policies. PostgREST anon/authenticated clients receive zero rows, while FastAPI operates seamlessly through the privileged database connection.
2. **Supabase Auth JWKS Verification + HMAC-SHA256 Expiring Share Tokens:** `SupabaseJwtVerifier` validates Bearer tokens against `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` (caching keys via `PyJWKClient`) with an optional `HS256` fallback (`SUPABASE_JWT_SECRET`). For customer sharing, `HmacShareTokenService` derives a domain-separated key from `SOLIA_MASTER_KEY` to mint URL-safe expiring tokens (`default 7 days`), keeping `sunat-artifacts` 100% private and enforcing `ensure_pdf_generation_allowed()` on every download.
3. **Pure-Python `FpdfReceiptRenderer` (`fpdf2` + `qrcode[pil]`):** Renders both 80mm thermal tickets (dynamic height) and A4 business invoices with Spanish accents, embedded SUNAT QR PNG, `DigestValue`, and legal footers with zero native OS dependencies.

### Consequences & Trade-offs

- **Positive:**
  - Zero PostgREST data leakage even if a Supabase anon key is inspected in the browser PWA.
  - Stateless, tamper-proof, expiring PDF links work seamlessly in 1-tap `wa.me` WhatsApp messages while preserving private storage and the No-CDR, No-PDF gate.
  - Zero native binary headaches on Windows, GitHub Actions, or slim Linux containers; `PdfGeneratorPort` remains swappable if custom branded HTML templates are ever needed later.
- **Negative / Trade-offs:**
  - `fpdf2` layouts are written imperatively in Python rather than HTML/CSS.
  - Because HMAC share tokens are stateless, revoking an individual unexpired share link before TTL requires rotating `SOLIA_MASTER_KEY` or moving to stored revocation tokens if future business requirements demand per-link revocation.
