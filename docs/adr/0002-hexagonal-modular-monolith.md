# ADR-0002: Modular Monolith with Hexagonal Architecture (Ports & Adapters)

- **Status:** Accepted
- **Date:** 2026-12-24
- **Deciders:** Piero Cahuana

## Context and Problem Statement

Solia combines high-precision tax accounting, stateful external SOAP calls to SUNAT (which are prone to latency and timeouts), multi-RUC credential isolation, and an external LLM provider for drafting. The architecture must enable fast, deterministic unit testing without network calls, remain simple to deploy for a solo developer, and allow future coupling with **FacturaTotal**.

## Decision Drivers

- **Testability:** Core tax math and receipt state transitions must be testable in isolation (target >= 85% coverage).
- **Low operational overhead:** Simple local setup and cost-effective hosting.
- **Replaceability:** Ability to swap LLM providers, storage backends, or SUNAT adapters without touching business rules.
- **Data consistency:** Atomic sequential numbering per RUC/series requires single-database ACID transactions.

## Considered Options

1. **Flat Layered MVC / Fat FastAPI Routers**
2. **Distributed Microservices**
3. **Modular Monolith with Hexagonal Architecture (Ports & Adapters)**

## Decision Outcome

**Chosen option:** **Option 3 — Modular Monolith with Hexagonal Architecture.**

The backend is organized into four strict layers within a single deployable service:
- `domain/`: Pure Python models, `Decimal` tax calculator, and receipt state machine (`DRAFT -> SIGNING -> SENDING -> ACCEPTED | REJECTED | PENDING_VERIFICATION`). Zero framework or I/O imports.
- `application/`: Use cases and abstract Ports (`Protocol`/`ABC`) for repositories, SUNAT SOAP gateway, XML signer, RUC/DNI lookup, and LLM draft extraction.
- `infrastructure/`: Concrete adapters (Jinja2 UBL 2.1, `signxml`, `zeep`, PostgreSQL/SQLAlchemy, Supabase Storage, LLM client, PDF/QR renderer).
- `presentation/`: FastAPI routers, Pydantic request/response schemas, and OpenAPI contract.

### Consequences & Trade-offs

- **Positive:** Domain tests execute in milliseconds with fake adapters; avoids distributed-transaction complexity of microservices; clean boundaries simplify future integration into FacturaTotal.
- **Negative:** Introduces additional boilerplate (interfaces, DTO mappings) compared to flat CRUD scripts.
- **Mitigation:** Keep internal abstractions minimal and pragmatic—create a Port only where an external boundary exists (DB, SUNAT, LLM, Storage, RUC lookup).
