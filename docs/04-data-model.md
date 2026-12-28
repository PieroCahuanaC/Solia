# Data Model & Persistence Architecture — Solia

**Database Engine:** PostgreSQL 15+ (Supabase Managed, Session Pooler compatible)  
**ORM & Migrations:** SQLAlchemy 2.0 (`DeclarativeBase`, portable types for SQLite unit tests) + Alembic  
**Artifact Storage:** Private Supabase Storage bucket (`sunat-artifacts`) via `FileStoragePort`  
**Related ADRs:** [ADR-0002](adr/0002-hexagonal-modular-monolith.md), [ADR-0005](adr/0005-supabase-persistence-and-secret-encryption.md)

---

## 1. Entity-Relationship Diagram (5 Core Tables)

```mermaid
erDiagram
    companies ||--o{ document_series : "owns series"
    companies ||--o{ products : "maintains optional catalog"
    companies ||--o{ receipts : "issues receipts"
    receipts ||--|{ receipt_items : "contains line snapshots"
    products ||--o{ receipt_items : "optionally linked"
    receipts ||--o{ receipts : "voided by credit note"

    companies {
        uuid id PK
        varchar_11 ruc UK
        varchar_200 legal_name
        varchar_200 trade_name
        varchar_6 ubigeo
        varchar_300 address
        varchar_100 department
        varchar_100 province
        varchar_100 district
        varchar_4 address_type_code
        varchar_16 sunat_env
        varchar_64 sol_user
        text sol_password_encrypted
        bytea pfx_encrypted
        text pfx_password_encrypted
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    document_series {
        uuid id PK
        uuid company_id FK
        varchar_2 document_type
        varchar_4 series
        integer current_correlative
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    products {
        uuid id PK
        uuid company_id FK
        varchar_200 canonical_name
        varchar_100 category
        numeric_14_2 suggested_price
        numeric_14_2 min_price
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    receipts {
        uuid id PK
        uuid company_id FK
        uuid reference_receipt_id FK
        varchar_2 document_type
        varchar_4 series
        integer correlative
        date issue_date
        time issue_time
        varchar_1 customer_id_type
        varchar_15 customer_id_number
        varchar_200 customer_legal_name
        varchar_3 currency
        numeric_5_4 igv_rate
        numeric_14_2 op_gravada
        numeric_14_2 total_igv
        numeric_14_2 payable_total
        varchar_32 status
        varchar_128 digest_value
        varchar_32 sunat_code
        text sunat_description
        text sunat_notes_json
        varchar_2 reference_document_type
        varchar_4 reference_series
        integer reference_correlative
        varchar_2 credit_note_reason_code
        varchar_250 credit_note_reason_description
        varchar_500 xml_storage_path
        varchar_500 cdr_storage_path
        timestamptz created_at
        timestamptz updated_at
    }

    receipt_items {
        uuid id PK
        uuid receipt_id FK
        uuid product_id FK
        integer line_number
        varchar_300 description
        varchar_10 unit_code
        numeric_14_4 quantity
        numeric_18_10 unit_value_excl_igv
        numeric_14_2 unit_price_incl_igv
        numeric_14_2 line_extension_amount
        numeric_14_2 igv_amount
        numeric_14_2 line_total_amount
    }
```

---

## 2. Complete Data Dictionary

| Table | Column | PostgreSQL Type | Constraints | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `companies` | `id` | `UUID` | `PRIMARY KEY` | Tenant surrogate identifier |
| `companies` | `ruc` | `VARCHAR(11)` | `NOT NULL, UNIQUE` | 11-digit Peruvian taxpayer RUC |
| `companies` | `legal_name` | `VARCHAR(200)` | `NOT NULL` | Registered legal name (*Razón Social*) |
| `companies` | `trade_name` | `VARCHAR(200)` | `NOT NULL` | Commercial name (*Nombre Comercial*) |
| `companies` | `ubigeo` | `VARCHAR(6)` | `NOT NULL` | INEI 6-digit Ubigeo code |
| `companies` | `address` | `VARCHAR(300)` | `NOT NULL` | Fiscal street address |
| `companies` | `department` | `VARCHAR(100)` | `NOT NULL` | Fiscal department |
| `companies` | `province` | `VARCHAR(100)` | `NOT NULL` | Fiscal province |
| `companies` | `district` | `VARCHAR(100)` | `NOT NULL` | Fiscal district |
| `companies` | `address_type_code` | `VARCHAR(4)` | `NOT NULL, DEFAULT '0000'` | SUNAT establishment code (*Código de anexo*) |
| `companies` | `sunat_env` | `VARCHAR(16)` | `NOT NULL, DEFAULT 'beta'` | Target SUNAT environment (`beta` or `prod`) |
| `companies` | `sol_user` | `VARCHAR(64)` | `NOT NULL` | Secondary SOL username (excluding RUC prefix) |
| `companies` | `sol_password_encrypted` | `TEXT` | `NOT NULL` | Fernet-encrypted secondary SOL password |
| `companies` | `pfx_encrypted` | `BYTEA` | `NOT NULL` | Fernet-encrypted PKCS#12 (`.pfx`) certificate bytes |
| `companies` | `pfx_password_encrypted` | `TEXT` | `NOT NULL` | Fernet-encrypted `.pfx` passphrase |
| `companies` | `is_active` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | Soft-disable flag for multi-RUC tenants |
| `companies` | `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | UTC audit timestamps |
| `document_series` | `id` | `UUID` | `PRIMARY KEY` | Series surrogate identifier |
| `document_series` | `company_id` | `UUID` | `NOT NULL, FK -> companies.id` | Owning tenant RUC |
| `document_series` | `document_type` | `VARCHAR(2)` | `NOT NULL` | Catalog 01 (`01`, `03`, `07`) |
| `document_series` | `series` | `VARCHAR(4)` | `NOT NULL` | 4-char series (`F001`, `B001`, `FC01`, `BC01`) |
| `document_series` | `current_correlative` | `INTEGER` | `NOT NULL, DEFAULT 0` | Last allocated correlative (locked with `FOR UPDATE`) |
| `document_series` | `is_active` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | Controls whether series accepts new emissions |
| `document_series` | *(composite)* | — | `UNIQUE (company_id, document_type, series)` | Prevents duplicate series rows per tenant |
| `products` | `id` | `UUID` | `PRIMARY KEY` | Catalog item surrogate identifier |
| `products` | `company_id` | `UUID` | `NOT NULL, FK -> companies.id` | Owning tenant RUC |
| `products` | `canonical_name` | `VARCHAR(200)` | `NOT NULL` | Canonical product name (anti-duplicate key per RUC) |
| `products` | `category` | `VARCHAR(100)` | `NULL` | Optional display/filter category |
| `products` | `suggested_price` | `NUMERIC(14, 2)` | `NOT NULL` | Default tax-inclusive price in `PEN` |
| `products` | `min_price` | `NUMERIC(14, 2)` | `NULL` | Optional floor price triggering soft UI warning (`<= suggested_price`) |
| `products` | `is_active` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | Soft-archive flag |
| `products` | *(composite)* | — | `UNIQUE (company_id, canonical_name)` | Guarantees canonical uniqueness per tenant |
| `receipts` | `id` | `UUID` | `PRIMARY KEY` | Receipt surrogate identifier |
| `receipts` | `company_id` | `UUID` | `NOT NULL, FK -> companies.id` | Issuing tenant RUC |
| `receipts` | `reference_receipt_id` | `UUID` | `NULL, FK -> receipts.id` | Links a Credit Note (`07`) to the original `ACCEPTED` receipt |
| `receipts` | `document_type` | `VARCHAR(2)` | `NOT NULL` | Catalog 01 (`01`, `03`, `07`) |
| `receipts` | `series` | `VARCHAR(4)` | `NOT NULL` | Receipt series |
| `receipts` | `correlative` | `INTEGER` | `NOT NULL` | Sequential correlative assigned atomically |
| `receipts` | `issue_date` / `issue_time` | `DATE` / `TIME` | `NOT NULL` | Legal emission date and time |
| `receipts` | `customer_id_type` | `VARCHAR(1)` | `NOT NULL` | Catalog 06 (`6` RUC, `1` DNI, `-` anonymous) |
| `receipts` | `customer_id_number` | `VARCHAR(15)` | `NOT NULL` | Customer RUC, DNI, or `-` |
| `receipts` | `customer_legal_name` | `VARCHAR(200)` | `NOT NULL` | Buyer legal name or `CLIENTE VARIOS` |
| `receipts` | `currency` | `VARCHAR(3)` | `NOT NULL, DEFAULT 'PEN'` | ISO 4217 currency code |
| `receipts` | `igv_rate` | `NUMERIC(5, 4)` | `NOT NULL, DEFAULT 0.1800` | Applied IGV tax rate (`Decimal`) |
| `receipts` | `op_gravada` | `NUMERIC(14, 2)` | `NOT NULL` | Total taxable base (*Operaciones Gravadas*) |
| `receipts` | `total_igv` | `NUMERIC(14, 2)` | `NOT NULL` | Total IGV amount |
| `receipts` | `payable_total` | `NUMERIC(14, 2)` | `NOT NULL` | Exact payable amount (`op_gravada + total_igv`) |
| `receipts` | `status` | `VARCHAR(32)` | `NOT NULL` | State machine (`DRAFT`, `SIGNING`, `SENDING`, `ACCEPTED`, `REJECTED`, `PENDING_VERIFICATION`) |
| `receipts` | `digest_value` | `VARCHAR(128)` | `NULL` | Base64 XMLDSig `DigestValue` for official SUNAT QR |
| `receipts` | `sunat_code` | `VARCHAR(32)` | `NULL` | SUNAT CDR `ResponseCode` or SOAP Fault code |
| `receipts` | `sunat_description` | `TEXT` | `NULL` | SUNAT response description / error text |
| `receipts` | `sunat_notes_json` | `TEXT` | `NOT NULL, DEFAULT '[]'` | JSON-serialized tuple of SUNAT CDR observation notes |
| `receipts` | `reference_document_type` | `VARCHAR(2)` | `NULL` | Original document type (`01` or `03`) for Credit Notes |
| `receipts` | `reference_series` | `VARCHAR(4)` | `NULL` | Original series for Credit Notes |
| `receipts` | `reference_correlative` | `INTEGER` | `NULL` | Original correlative for Credit Notes |
| `receipts` | `credit_note_reason_code` | `VARCHAR(2)` | `NULL` | Catalog 09 code (`01` for full cancellation) |
| `receipts` | `credit_note_reason_description` | `VARCHAR(250)` | `NULL` | Human-readable cancellation reason |
| `receipts` | `xml_storage_path` | `VARCHAR(500)` | `NULL` | Object key of signed XML in `sunat-artifacts` |
| `receipts` | `cdr_storage_path` | `VARCHAR(500)` | `NULL` | Object key of SUNAT CDR XML in `sunat-artifacts` |
| `receipts` | *(composite)* | — | `UNIQUE (company_id, document_type, series, correlative)` | Hard database guard against duplicate numbering |
| `receipt_items` | `id` | `UUID` | `PRIMARY KEY` | Line item surrogate identifier |
| `receipt_items` | `receipt_id` | `UUID` | `NOT NULL, FK -> receipts.id (CASCADE)` | Parent receipt |
| `receipt_items` | `product_id` | `UUID` | `NULL, FK -> products.id (SET NULL)` | Optional link to catalog item (null for ad-hoc free-text lines) |
| `receipt_items` | `line_number` | `INTEGER` | `NOT NULL` | 1-based UBL line index |
| `receipt_items` | `description` | `VARCHAR(300)` | `NOT NULL` | Immutable historical line description |
| `receipt_items` | `unit_code` | `VARCHAR(10)` | `NOT NULL` | UN/ECE rec 20 unit code (`NIU`, `ZZ`, etc.) |
| `receipt_items` | `quantity` | `NUMERIC(14, 4)` | `NOT NULL` | Exact `Decimal` quantity |
| `receipt_items` | `unit_value_excl_igv` | `NUMERIC(18, 10)` | `NOT NULL` | 10-decimal UBL 2.1 tax-exclusive unit value |
| `receipt_items` | `unit_price_incl_igv` | `NUMERIC(14, 2)` | `NOT NULL` | 2-decimal tax-inclusive unit price |
| `receipt_items` | `line_extension_amount` | `NUMERIC(14, 2)` | `NOT NULL` | 2-decimal line taxable base |
| `receipt_items` | `igv_amount` | `NUMERIC(14, 2)` | `NOT NULL` | 2-decimal line IGV |
| `receipt_items` | `line_total_amount` | `NUMERIC(14, 2)` | `NOT NULL` | 2-decimal exact line total |

---

## 3. Normalization (3NF) & Controlled Denormalization Rationale

The core schema adheres to **Third Normal Form (3NF)** for mutable master entities (`companies`, `document_series`, `products`) so each RUC's fiscal data, credentials, series counters, and canonical catalog items have a single source of truth.

**Intentional Legal Snapshot Denormalization on `receipts` and `receipt_items`:**
- Under SUNAT electronic record-keeping regulations, an issued electronic receipt is an **immutable tax document**.
- `receipt_items` intentionally copies `description`, `unit_code`, `unit_value_excl_igv`, `unit_price_incl_igv`, `line_extension_amount`, `igv_amount`, and `line_total_amount` at issuance time rather than reading them through `product_id`.
- Consequently:
  1. Updating a product's `canonical_name` or `suggested_price` in `products` **never mutates historical receipts**.
  2. Negotiating a price (*regateo*) at point of sale overrides only the line's sale price without creating duplicate rows in `products`.
  3. Deleting/archiving a product (`ON DELETE SET NULL`) preserves complete tax auditability.
- Similarly, `receipts` stores `reference_document_type`, `reference_series`, and `reference_correlative` alongside `reference_receipt_id` so Credit Note UBL 2.1 XMLs remain self-contained even if historical receipts were imported externally.

---

## 4. Concurrency & Sequential Numbering Integrity (`UC-03`)

SUNAT strictly rejects duplicate `(RUC, DocumentType, Series, Correlative)` tuples and penalizes numbering collisions. Solia enforces atomic numbering at two layers:

1. **Pessimistic Row-Level Lock (`SELECT ... FOR UPDATE`):** Inside `SqlAlchemyCompanyRepository.allocate_next_correlative()`, PostgreSQL acquires a row lock on the target `document_series` row:
   ```sql
   SELECT id, current_correlative
   FROM document_series
   WHERE company_id = :company_id
     AND document_type = :document_type
     AND series = :series
     AND is_active = true
   FOR UPDATE;
   ```
   Concurrent transactions targeting the same `(company_id, document_type, series)` block until the active transaction increments `current_correlative = current_correlative + 1` and commits, serializing sequence assignment (`F001-11`, `F001-12`, ...) with zero collisions.
2. **Database Uniqueness Safety Net:** `receipts` enforces `UNIQUE (company_id, document_type, series, correlative)` at the schema level so no bug or out-of-band insert can ever persist a duplicate correlative.
3. **Double-Voiding Guard:** Before issuing a Credit Note (`07`), `VoidPersistedReceiptUseCase` queries `has_accepted_credit_note(original_receipt_id)` to prevent issuing multiple cancellation Credit Notes against the same `ACCEPTED` receipt.

---

## 5. Indexing, Backup/Restore & Catalog Migration Strategy

### Indexing Strategy
- **`ix_document_series_company_id`** on `document_series(company_id)` + unique composite `(company_id, document_type, series)` for fast tenant series lookup and row locking.
- **`ix_products_company_canonical_name`** on `products(company_id, canonical_name)` for fast per-tenant catalog search and duplicate prevention.
- **`ix_receipts_company_issue_date`** on `receipts(company_id, issue_date)` for mobile history pagination and date-range filters.
- **`ix_receipts_company_status`** on `receipts(company_id, status)` for instant lookup of `PENDING_VERIFICATION` receipts awaiting `getStatusCdr` reconciliation.
- **`ix_receipts_reference_receipt_id`** on `receipts(reference_receipt_id)` for fast Credit Note double-voiding checks.
- **`ix_receipt_items_receipt_id`** on `receipt_items(receipt_id)` for eager loading receipt line items.

### Backup & Restore Policy
- **Database (Supabase PostgreSQL):** Relies on Supabase automated daily snapshots (and Point-in-Time Recovery / PITR on Pro plans) plus deterministic Alembic schema migrations tracked in version control (`migrations/versions/`).
- **XML & CDR Artifacts (`sunat-artifacts`):** Stored in a private Supabase Storage bucket partitioned by `{ruc}/{YYYY}/{MM}/{sunat_filename}.xml` and `R-{sunat_filename}.xml`. Periodic encrypted exports (S3/cold storage sync) satisfy SUNAT's 5-year statutory retention period.
- **Master Key Recovery:** `SOLIA_MASTER_KEY` (Fernet key) is managed strictly outside the database (deployment secrets vault + encrypted offline backup). Rotating or losing this key without re-encrypting `companies` secrets renders stored `.pfx` bundles unreadable, so key-rotation runbooks must re-encrypt rows in a single maintenance window.

### Historical Catalog Migration Strategy (Emprender SUNAT / Menú SOL)
MYPES migrating from Emprender SUNAT often hold hundreds of near-duplicate products (e.g., `"SILLA ERGONOMICA"`, `"Silla ergonomica 149.99"`, `"SILLA ERGONOMICA NEGRA"`). Rather than importing raw polluted lists:
1. Extract distinct item descriptions and historical unit prices from prior signed XMLs or Menú SOL exports.
2. Run an offline, human-reviewed AI deduplication pass to cluster synonymous descriptions into canonical items (`canonical_name`), deriving `suggested_price` (mode/median) and optional `min_price`.
3. Bulk-load the approved canonical list into `products` per `company_id`, leaving past XML history intact.
