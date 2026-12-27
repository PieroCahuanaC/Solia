# System Architecture — Solia

**Architecture Style:** Modular Monolith with Hexagonal Architecture (Ports & Adapters)  
**Target Domain:** Multi-RUC Electronic Invoicing (`SEE del Contribuyente` — Peru / SUNAT)  
**Related ADRs:** [ADR-0001](adr/0001-direct-sunat-pure-python.md), [ADR-0002](adr/0002-hexagonal-modular-monolith.md), [ADR-0003](adr/0003-deterministic-tax-engine-with-ai-hitl.md), [ADR-0004](adr/0004-sunat-xmldsig-sha256-and-local-wsdl.md)

---

## 1. Hexagonal Architecture (Ports & Adapters)

Dependencies point strictly inward toward `src/solia/domain/`. The domain package contains **zero third-party imports** (Python standard library only) and enforces deterministic `Decimal` arithmetic (`ROUND_HALF_UP`), SUNAT document invariants, and receipt lifecycle state transitions.

```mermaid
flowchart TB
    subgraph Presentation["Presentation Layer (src/solia/presentation/)"]
        API["FastAPI Routers & Pydantic Schemas"]
        PWA["Mobile-First PWA (AI Copilot + Manual Form)"]
    end

    subgraph Application["Application Layer (src/solia/application/)"]
        IssueUC["IssueReceiptUseCase"]
        ReconcileUC["ReconcileReceiptUseCase"]
        DraftUC["DraftReceiptUseCase (HITL)"]
        subgraph Ports["Abstract Ports (Protocol)"]
            XmlRendererPort["XmlRendererPort"]
            XmlSignerPort["XmlSignerPort"]
            SunatGatewayPort["SunatGatewayPort"]
            RepoPort["ReceiptRepositoryPort"]
            LlmPort["LlmIntentExtractorPort"]
        end
    end

    subgraph Domain["Domain Layer (src/solia/domain/ — Stdlib Only)"]
        TaxEngine["tax_engine.py (18% IGV Decimal Engine)"]
        StateMachine["state_machine.py (No-CDR, No-PDF Gate)"]
        Models["models.py (Factura 01, Boleta 03, Credit Note 07)"]
        AmountWords["amount_words.py (Spanish Legal Words)"]
    end

    subgraph Infrastructure["Infrastructure Layer (src/solia/infrastructure/)"]
        JinjaRenderer["JinjaUblXmlRenderer (UBL 2.1 Templates)"]
        SignXml["SignXmlSigner (XMLDSig RSA-SHA256)"]
        ZeepGateway["ZeepSunatGateway (Local WSDLs + SOAP)"]
        PostgresAdapter["PostgreSQL / SQLAlchemy + Storage"]
        LlmAdapter["Zero-Training LLM Client + RUC/DNI Lookup"]
        PdfRenderer["PDF & Official SUNAT QR Renderer"]
    end

    PWA --> API
    API --> IssueUC
    API --> ReconcileUC
    API --> DraftUC

    IssueUC --> Domain
    ReconcileUC --> Domain
    DraftUC --> Domain

    IssueUC --> XmlRendererPort
    IssueUC --> XmlSignerPort
    IssueUC --> SunatGatewayPort
    ReconcileUC --> SunatGatewayPort
    DraftUC --> LlmPort
    IssueUC --> RepoPort

    JinjaRenderer -. implements .-> XmlRendererPort
    SignXml -. implements .-> XmlSignerPort
    ZeepGateway -. implements .-> SunatGatewayPort
    PostgresAdapter -. implements .-> RepoPort
    LlmAdapter -. implements .-> LlmPort
    PdfRenderer --> StateMachine
```

---

## 2. Receipt Lifecycle State Machine & Compliance Gate

Every receipt follows explicit legal transitions enforced by `transition_status()` in [state_machine.py](../src/solia/domain/state_machine.py). Customer-facing PDF and QR generation is gated by `can_generate_pdf(status)` (**No-CDR, No-PDF rule**): only `ACCEPTED` receipts unlock PDF release.

```mermaid
stateDiagram-v2
    [*] --> DRAFT: Human confirms or edits draft

    DRAFT --> SIGNING: IssueReceiptUseCase.execute()
    SIGNING --> DRAFT: Local render/sign failure rollback
    SIGNING --> SENDING: XML signed & DigestValue stored

    SENDING --> ACCEPTED: SUNAT CDR ResponseCode == "0"
    SENDING --> REJECTED: SUNAT SOAP Fault or non-zero CDR code
    SENDING --> PENDING_VERIFICATION: Network timeout / connection reset

    PENDING_VERIFICATION --> ACCEPTED: ReconcileReceiptUseCase (getStatusCdr -> CDR "0")
    PENDING_VERIFICATION --> REJECTED: ReconcileReceiptUseCase (getStatusCdr -> rejected/missing)
    PENDING_VERIFICATION --> PENDING_VERIFICATION: Reconciliation query timeout

    ACCEPTED --> [*]: Terminal (PDF & QR UNLOCKED; voidable via Credit Note 07)
    REJECTED --> [*]: Terminal (PDF strictly BLOCKED)

    note right of ACCEPTED
        No-CDR, No-PDF Gate:
        can_generate_pdf() == True ONLY here
    end note
```

---

## 3. Synchronous Issuance (`sendBill`) & Timeout Recovery (`getStatusCdr`)

```mermaid
sequenceDiagram
    actor User as Taxpayer User (HITL)
    participant UseCase as IssueReceiptUseCase / ReconcileReceiptUseCase
    participant Domain as Domain Engine (models, state_machine)
    participant Renderer as JinjaUblXmlRenderer
    participant Signer as SignXmlSigner
    participant Gateway as ZeepSunatGateway (Local WSDLs)
    participant SUNAT as SUNAT SOAP Services

    User->>UseCase: Click "Confirm & Issue" (DRAFT Receipt)
    UseCase->>Domain: transition_status(DRAFT -> SIGNING)
    UseCase->>Renderer: render(receipt) [01/03 -> Invoice, 07 -> CreditNote]
    Renderer-->>UseCase: Unsigned UBL 2.1 XML (ISO-8859-1)
    UseCase->>Signer: sign(xml_str, pfx_bytes, pfx_password)
    Signer-->>UseCase: SignedXmlResult (xml_bytes, digest_value)
    UseCase->>Domain: transition_status(SIGNING -> SENDING)
    UseCase->>Gateway: send_bill(filename_base, signed_xml_bytes, SOL creds)
    Gateway->>SUNAT: SOAP sendBill (in-memory ZIP + WSSE UsernameToken)

    alt CDR ResponseCode == "0"
        SUNAT-->>Gateway: CDR ZIP (ApplicationResponse code 0)
        Gateway-->>UseCase: SunatResponse(ACCEPTED, code="0", cdr_xml_bytes)
        UseCase->>Domain: transition_status(SENDING -> ACCEPTED)
        UseCase-->>User: Receipt ACCEPTED (PDF & QR unlocked)
    else SOAP Fault or non-zero CDR
        SUNAT-->>Gateway: SOAP Fault / CDR error code
        Gateway-->>UseCase: SunatResponse(REJECTED, code, description)
        UseCase->>Domain: transition_status(SENDING -> REJECTED)
        UseCase-->>User: Receipt REJECTED (PDF remains blocked)
    else Network Timeout / ConnectionError
        SUNAT--xGateway: Timeout / Connection reset
        Gateway-->>UseCase: SunatResponse(TIMEOUT)
        UseCase->>Domain: transition_status(SENDING -> PENDING_VERIFICATION)
        UseCase-->>User: Receipt PENDING_VERIFICATION (PDF remains blocked)

        User->>UseCase: Trigger ReconcileReceiptUseCase.execute()
        UseCase->>Gateway: get_status_cdr(ruc, type, series, correlative)
        Gateway->>SUNAT: SOAP getStatusCdr (billConsultService)
        SUNAT-->>Gateway: statusCdr (CDR ZIP or statusCode)
        Gateway-->>UseCase: SunatResponse(ACCEPTED | REJECTED | TIMEOUT)
        UseCase->>Domain: transition_status(PENDING_VERIFICATION -> final)
        UseCase-->>User: Reconciled status (PDF unlocked iff ACCEPTED)
    end
```

---

## 4. Security & OWASP Top 10 Baseline

| Control Area | OWASP Reference | Solia Architectural Safeguard |
| :--- | :--- | :--- |
| **Multi-RUC Tenant Isolation** | A01: Broken Access Control | Every receipt, series counter, `.pfx` bundle, and SOL credential is scoped to a `tenant_id` (RUC). All API queries enforce authenticated tenant ownership checks and row-level filtering. |
| **Certificate & SOL Secret Encryption** | A02: Cryptographic Failures | Tenant `.pfx` files and secondary SOL passwords are encrypted at rest (AES-256 / Fernet via environment-managed master key) and decrypted exclusively in memory during signing and SOAP submission. |
| **XML & Template Safety** | A03: Injection | Jinja2 runs with `autoescape=True` and `StrictUndefined` to prevent XML injection. Domain inputs (`ruc`, `ubigeo`, `series`, `correlative`, `Decimal` amounts) are strictly validated before reaching templates. |
| **AI Prompt & HITL Boundary** | A04: Insecure Design / LLM08 | LLMs are restricted to JSON *Structured Outputs* for intent extraction only. AI never computes monetary totals, never accesses `.pfx`/SOL credentials, and never invokes `IssueReceiptUseCase` without explicit human confirmation. |
| **Deterministic Monetary Integrity** | A04: Insecure Design | Floating-point (`float`) arithmetic is explicitly banned at runtime and by `mypy --strict`; all monetary calculations use `decimal.Decimal` (`ROUND_HALF_UP`) with 10-decimal UBL unit values and 2-decimal totals. |
| **Compliance Release Gate** | A08: Software & Data Integrity | `can_generate_pdf()` enforces the No-CDR, No-PDF rule so unsigned, rejected, or timed-out receipts can never be distributed to customers. |
| **No-Secrets Public Repo Hygiene** | A05: Security Misconfiguration | `.gitignore` blocks `.env`, `.pfx`, `.p12`, `.pem`, `.key`, `.crt`, `certs/`, `storage/`, `artifacts/`, and `*.zip`. Integration tests generate temporary self-signed `.pfx` bundles purely in memory. |
| **Dependency & Static Verification** | A06: Vulnerable Components | CI enforces `ruff check .`, `mypy src` (`strict = true`), and `pytest --cov=src/solia/domain --cov-fail-under=85` on every push and pull request to `main`. |
