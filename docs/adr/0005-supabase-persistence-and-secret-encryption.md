# ADR-0005: Supabase PostgreSQL Persistence, Fernet Secret Encryption & Private Storage Adapter

- **Status:** Accepted
- **Date:** 2026-12-27
- **Deciders:** Piero Cahuana

## Context and Problem Statement

Increment 1 validated Solia's pure-Python UBL 2.1 rendering, XMLDSig signing, and live SUNAT Beta transmission (`ResponseCode 0`). Moving to Increment 2 requires durable multi-RUC persistence: storing per-tenant fiscal profiles, encrypted `.pfx` certificates and secondary SOL passwords, atomic sequential correlatives under concurrent requests (`UC-03`), an optional anti-duplicate product catalog (`FR-11`), receipt history with Credit Note linkage, and immutable XML/CDR binary artifacts.

## Decision Drivers

- **ACID concurrency guarantees:** Row-level locking (`SELECT ... FOR UPDATE`) for gap-free, collision-free correlative numbering per `(company_id, document_type, series)`.
- **Zero-cost/low-overhead managed hosting:** Single managed PostgreSQL + private object storage platform suitable for a solo engineer and portfolio deployment.
- **Strict secret protection at rest (Law No. 29733 & OWASP A02):** Tenant `.pfx` bundles and SOL credentials must never be stored in plaintext in the database.
- **Fast offline CI & Hexagonal replaceability:** Unit tests must run offline in milliseconds without external network calls, and storage/database adapters must stay behind clean `Protocol` ports.

## Considered Options

### Relational Persistence
1. **Raw `psycopg` SQL queries without ORM/migrations.**
2. **Supabase Python SDK (`postgrest`) for all data access.**
3. **Supabase PostgreSQL via SQLAlchemy 2.0 + Alembic (Session Pooler compatible).**

### Secret Encryption at Rest
1. **Plaintext columns relying only on disk-level encryption.**
2. **PostgreSQL `pgcrypto` (database-side encryption).**
3. **Application-layer symmetric authenticated encryption (`cryptography.fernet.Fernet`) with env-injected `SOLIA_MASTER_KEY`.**

### Artifact Storage (Signed XML & CDR)
1. **Store XML/CDR blobs directly inside PostgreSQL `BYTEA` columns.**
2. **Official `supabase-py` SDK.**
3. **Private Supabase Storage bucket (`sunat-artifacts`) accessed via a lightweight `requests`-based REST adapter behind `FileStoragePort`.**

## Decision Outcome

**Chosen options:**
1. **Supabase PostgreSQL via SQLAlchemy 2.0 + Alembic:** Provides strict typed ORM models, reproducible schema migrations (`migrations/versions/`), `pool_pre_ping=True` resilience for Supabase's Session Pooler, native PostgreSQL `SELECT ... FOR UPDATE`, and portable SQLAlchemy types so offline unit tests run seamlessly against SQLite in-memory.
2. **Application-layer `FernetSecretCipher` (`SecretCipherPort`):** Uses `cryptography.fernet.Fernet` (AES-128-CBC + HMAC-SHA256 authenticated encryption) keyed by `SOLIA_MASTER_KEY`. Even if a SQL dump or read-only database credential is leaked, `.pfx` certificates and SOL passwords remain cryptographically unreadable.
3. **Lightweight REST `SupabaseFileStorage` (`FileStoragePort`):** Calls Supabase Storage's native REST API (`/storage/v1/object/{bucket}/{path}`) directly using `requests` (already in our dependency tree), avoiding heavy transitive dependency conflicts from `supabase-py` (`httpx`/`gotrue`/`realtime`) while keeping object storage 100% swappable (e.g., S3, R2, or `InMemoryFileStorage` for tests).

### Consequences & Trade-offs

- **Positive:**
  - True ACID `SELECT ... FOR UPDATE` locks on PostgreSQL (not possible through Supabase PostgREST).
  - Minimal, conflict-free Python dependency tree.
  - Application secrets are decrypted exclusively in memory inside `EmitPersistedReceiptUseCase` and never logged or persisted in plaintext.
  - Offline CI stays fast (< 3 seconds) using SQLite in-memory + `InMemoryFileStorage`.
- **Negative:**
  - `SOLIA_MASTER_KEY` becomes a critical operational secret requiring secure vault storage and offline backup.
  - SQLite in-memory does not replicate PostgreSQL's `FOR UPDATE` row-locking semantics; concurrent correlative locking must be verified via the live Supabase PostgreSQL integration test (`tests/integration/test_supabase_persistence.py`).
- **Mitigation:**
  - Document key-management responsibilities in `docs/04-data-model.md` and verify concurrent locking (`UC-03`) directly against live Supabase PostgreSQL in the `@pytest.mark.integration` suite.
