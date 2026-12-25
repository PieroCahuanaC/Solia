# ADR-0001: Direct SUNAT Integration (SEE del Contribuyente) in Pure Python

- **Status:** Accepted
- **Date:** 2026-12-24
- **Deciders:** Piero Cahuana

## Context and Problem Statement

Solia must generate UBL 2.1 XML documents, apply XMLDSig digital signatures, transmit electronic receipts (`01` Factura, `03` Boleta, `07` Credit Note) for multiple RUCs, and parse SUNAT's CDR acknowledgments. The project requires zero recurring per-RUC SaaS fees, full technical visibility for portfolio demonstration, and clean future integration with an existing Python/FastAPI ecosystem (**FacturaTotal**).

## Decision Drivers

- **Zero recurring third-party billing fees** across multiple RUCs.
- **Single-language maintainability** aligned with Python 3.12 and FastAPI.
- **Full ownership and transparency** of UBL 2.1 generation, XMLDSig signing, and SOAP error handling.
- **Scoped complexity:** v1.0 strictly covers standard taxable operations (18% IGV, `PEN`, immediate cash payment), limiting UBL edge cases.

## Considered Options

1. **Third-party PSE API (e.g., NubeFacT, tefacturo.pe)**
2. **Direct SUNAT via Greenter (PHP) Docker Sidecar**
3. **Direct SUNAT in Pure Python (`jinja2`, `lxml`, `signxml`, `cryptography`, `zeep`)**

## Decision Outcome

**Chosen option:** **Option 3 — Direct SUNAT in Pure Python.**

Implementing the UBL 2.1 generator, XMLDSig signer, and SOAP client natively in Python eliminates per-RUC SaaS fees, avoids maintaining a polyglot PHP/Python stack for a solo engineer, and keeps all cryptographic and tax-compliance mechanics transparent in the codebase.

### Consequences & Trade-offs

- **Positive:** Zero monthly intermediary fees; unified debugging, typing (`mypy`), and testing (`pytest`) in one language; strong portfolio proof of deep integration engineering.
- **Negative:** Solia owns UBL 2.1 template accuracy and must track future SUNAT schema/validation updates directly.
- **Mitigation:** Keep the SUNAT transmission and signing logic isolated behind Hexagonal ports (`SunatGateway`, `XmlSigner`). If future versions require complex tax regimes (e.g., detracciones, GRE, multi-currency), a Greenter sidecar or PSE adapter can be plugged in without rewriting domain logic.
