# Solia

[![CI](https://github.com/PieroCahuanaC/Solia/actions/workflows/ci.yml/badge.svg)](https://github.com/PieroCahuanaC/Solia/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![Domain Coverage 100%](https://img.shields.io/badge/domain%20coverage-100%25-brightgreen)

**Multi-RUC electronic invoicing engine for Peru / SUNAT (`SEE del Contribuyente`) in pure Python with Hexagonal Architecture and Human-in-the-Loop (HITL) AI drafting.**

---

## Why Solia?

Small and micro businesses (MYPES) in Peru face persistent friction with **Emprender SUNAT** while commercial PSE SaaS platforms charge recurring monthly fees per RUC. Solia solves these real-world operational bottlenecks directly:

- **Zero per-RUC PSE fees:** Direct pure-Python integration with SUNAT's `SEE del Contribuyente` (UBL 2.1 XML generation, XMLDSig signing, in-memory ZIP packaging, SOAP `sendBill`, and `getStatusCdr` timeout recovery).
- **Default tax-inclusive 18% IGV math (zero cent drift):** Sellers enter the final price charged to the customer (`igv_included = true` by default, with an optional `+ IGV` toggle). Internal tax-exclusive unit values are computed to 10 decimal places for UBL 2.1 compliance—eliminating external "IGV calculator" apps and multi-unit rounding drift (e.g., `10 × S/ 150.00` totals exactly `S/ 1,500.00`, never `S/ 1,500.02`).
- **Minimalist mobile-first UX:** Home screen focused strictly on Boleta (`03`), Factura (`01`), and the AI drafting copilot—without GRE, ICBPER, or Credit Note clutter (cancellations live discreetly inside receipt history).
- **Anti-duplicate product catalog:** Optional per-RUC catalog with `suggested_price` and soft `min_price` guardrails that decouples negotiated sale prices (*regateo*) from catalog records so duplicate products are never created.
- **Deterministic AI safety (HITL):** LLMs are strictly confined to structured intent extraction (JSON *Structured Outputs*). Python's `Decimal` engine computes every total, and explicit human confirmation is mandatory before any SUNAT submission.

---

## Architecture Snapshot

Solia is structured as a **Modular Monolith with Hexagonal Architecture (Ports & Adapters)** where all dependencies point inward toward the pure-Python domain core:

- **`src/solia/domain/`** — Pure Python standard library only (**zero third-party imports**). Houses the deterministic 18% IGV tax engine (`Decimal` + `ROUND_HALF_UP`), receipt lifecycle state machine (`DRAFT -> SIGNING -> SENDING -> ACCEPTED | REJECTED | PENDING_VERIFICATION`), **No-CDR, No-PDF** compliance gate, SUNAT document invariants (`01`, `03`, `07`), and Spanish amount-to-words converter.
- **`src/solia/application/`** — Abstract Hexagonal ports (`Protocol`) and use cases (`IssueReceiptUseCase`, `ReconcileReceiptUseCase`).
- **`src/solia/infrastructure/`** — Concrete adapters (`JinjaUblXmlRenderer`, `SignXmlSigner`, `ZeepSunatGateway` with bundled local WSDLs, SQLAlchemy 2.0 + Alembic on Supabase PostgreSQL, `FernetSecretCipher`, `HmacShareTokenService`, `SupabaseFileStorage`, and pure-Python `FpdfReceiptRenderer`).
- **`src/solia/presentation/`** — FastAPI REST API (`create_app`), Pydantic v2 `Decimal` schemas, Supabase Auth JWKS JWT verification, and signed public PDF share endpoints.

See [docs/03-architecture.md](docs/03-architecture.md) for Mermaid component, state-machine, and sequence diagrams plus the OWASP Top 10 security baseline.

---

## Delivery Roadmap & Current Status

| Increment | Scope | Status |
| :--- | :--- | :--- |
| **Increment 1** | Pure-Python SUNAT Core Engine (`Factura 01`, `Boleta 03`, `Credit Note 07`, `getStatusCdr`, 107 offline unit tests, 100% domain coverage, 4/4 live SUNAT Beta `ResponseCode: 0`) | **Completed** |
| **Increment 2** | Multi-RUC Supabase PostgreSQL Persistence (SQLAlchemy 2.0 + Alembic + RLS Lockdown), Atomic Correlatives (`SELECT ... FOR UPDATE`), Fernet Secret Encryption, Private Supabase Storage, Flexible Product Catalog, Pure-Python 80mm/A4 PDF + SUNAT QR Renderer, Signed Share Links & FastAPI REST API (Supabase Auth JWT) | **Completed** |
| **Increment 3** | HITL AI Drafting Engine (Gemini primary + Groq optional), Local-Cache-First DNI/RUC Lookup (Decolecta), Emprender SUNAT A4 Default PDF, and Minimalist Mobile-First PWA (`frontend/` — React + TypeScript + Tailwind + Web Speech API + 1-Tap WhatsApp Sharing) | **Completed** |
| **Increment 4A** | Production Hardening (Per-Company SUNAT Prod/Beta Routing, `4xxx` Observation & `0100–1999` Recovery Classification, Fail-Fast Prod Config, Sliding-Window Rate Limiting, Safe JSON Logging), Operational CLI (`onboard_company.py`, `import_catalog.py`), Render + Vercel Packaging & Runbook | **Completed** |
| **Increment 4B** | Live Production Cutover (Real RUC 20 Onboarding, Prod RSA-SHA256 Checkpoint, Load & Security QA) | **Next** |

---

## Documentation Index (Docs-as-Code)

| Document | Description |
| :--- | :--- |
| [docs/01-product-spec.md](docs/01-product-spec.md) | Product vision, MYPE problem statement, MVP v1.0 scope, and regulatory constraints |
| [docs/02-requirements-bdd.md](docs/02-requirements-bdd.md) | Functional/non-functional requirements (`FR-01`–`FR-11`, ISO 25010) and Gherkin BDD criteria (`UC-01`–`UC-07`) |
| [docs/03-architecture.md](docs/03-architecture.md) | Hexagonal architecture, state-machine & sequence Mermaid diagrams, and OWASP Top 10 baseline |
| [docs/04-data-model.md](docs/04-data-model.md) | PostgreSQL 5-table ER diagram, data dictionary, 3NF/snapshot rationale, `FOR UPDATE` locking & migration plan |
| [docs/05-deployment-and-runbook.md](docs/05-deployment-and-runbook.md) | Render + Vercel deployment guide, secret rotation checklist, multi-RUC onboarding CLI & incident playbook |
| [docs/adr/0001-direct-sunat-pure-python.md](docs/adr/0001-direct-sunat-pure-python.md) | ADR-0001: Direct SUNAT integration (`SEE del Contribuyente`) in pure Python |
| [docs/adr/0002-hexagonal-modular-monolith.md](docs/adr/0002-hexagonal-modular-monolith.md) | ADR-0002: Modular monolith with Hexagonal Architecture (Ports & Adapters) |
| [docs/adr/0003-deterministic-tax-engine-with-ai-hitl.md](docs/adr/0003-deterministic-tax-engine-with-ai-hitl.md) | ADR-0003: Deterministic `Decimal` tax engine with AI Structured Outputs & mandatory HITL |
| [docs/adr/0004-sunat-xmldsig-sha256-and-local-wsdl.md](docs/adr/0004-sunat-xmldsig-sha256-and-local-wsdl.md) | ADR-0004: XMLDSig `RSA-SHA256` with `signxml 5.x` and bundled local SUNAT WSDLs |
| [docs/adr/0005-supabase-persistence-and-secret-encryption.md](docs/adr/0005-supabase-persistence-and-secret-encryption.md) | ADR-0005: Supabase PostgreSQL persistence, Fernet encryption at rest & private Storage adapter |
| [docs/adr/0006-fastapi-supabase-jwt-rls-and-fpdf2.md](docs/adr/0006-fastapi-supabase-jwt-rls-and-fpdf2.md) | ADR-0006: FastAPI + Supabase JWT/RLS lockdown, HMAC signed share links & pure-Python `fpdf2` |
| [docs/adr/0007-hitl-ai-drafting-and-identity-lookup.md](docs/adr/0007-hitl-ai-drafting-and-identity-lookup.md) | ADR-0007: HITL AI drafting (Gemini/Groq), local-cache-first DNI/RUC lookup & Emprender SUNAT A4 default PDF |

---

## Local Setup & Verification

```bash
# 1. Create and activate a virtual environment (Python 3.12+)
python -m venv .venv
# Windows (PowerShell): .\.venv\Scripts\Activate.ps1
# Linux / macOS:        source .venv/bin/activate

# 2. Install Solia in editable mode with dev dependencies
pip install -e ".[dev]"

# 3. Run static analysis (linter & strict type checking)
ruff check .
mypy src

# 4. Run offline unit tests with domain coverage gate (>= 85%)
pytest -m "not integration" --cov=src/solia/domain --cov-fail-under=85 --cov-report=term-missing

# 5. Run live SUNAT Beta + Supabase integration tests (Factura 01, Boleta 03, Credit Note 07)
pytest -m integration -s

# 6. Apply database migrations, seed the SUNAT Beta test company + catalog, and start FastAPI
alembic upgrade head
python scripts/seed_beta_company.py
uvicorn solia.presentation.main:app --reload

# 7. Start the Mobile-First PWA (in a second terminal, copy frontend/.env.example -> frontend/.env)
cd frontend
npm install
npm run dev
# Open http://127.0.0.1:5173 (Swagger API docs at http://127.0.0.1:8000/docs)
```

> **Zero Secrets on Disk:** The live SUNAT Beta integration suite generates a temporary self-signed RSA-2048 `.pfx` certificate purely in memory via `cryptography` and uses SUNAT's public Beta sandbox credentials (`20000000001` / `MODDATOS`), leaving zero `.pfx`, `.xml`, or `.zip` files on disk.

---

## Security & Compliance

- **Data Privacy (Peru — Law No. 29733 & D.S. 016-2024-JUS):** PII minimization, TLS in transit, and zero-training commercial LLM API tiers for AI drafting.
- **Encrypted Tenant Secrets:** Per-RUC `.pfx` certificates and secondary SOL credentials are encrypted at rest and decrypted only in memory during signing and SOAP transmission.
- **Mandatory HITL & No-CDR, No-PDF Gate:** No document is ever transmitted autonomously by AI, and customer-facing PDFs/QRs remain strictly blocked until SUNAT returns a verifiable accepted CDR (`ResponseCode 0`).
- **Public Repository Hygiene:** `.env`, `.pfx`/`.p12`/`.pem`/`.key`/`.crt`, and taxpayer XML/CDR/ZIP artifacts are strictly excluded via `.gitignore` and enforced by [AGENTS.md](AGENTS.md).
