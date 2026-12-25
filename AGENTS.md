# Solia Engineering Rules (AGENTS.md)

These rules are non-negotiable for all contributors and AI coding agents working in this repository.

1. **Language:** All code, identifiers, docstrings, comments, tests, commit messages, and documentation must be written in English.
2. **Hexagonal Architecture Boundaries:** Strictly enforce Ports & Adapters separation. `src/solia/domain/` must have **zero** third-party imports (Python standard library only) and zero I/O or framework dependencies.
3. **Deterministic Monetary Arithmetic:** **NEVER** use `float` for money, prices, quantities, tax rates, or totals. Strictly use `decimal.Decimal` with `ROUND_HALF_UP`. Tax-exclusive unit values for UBL 2.1 are quantized to 10 decimal places; monetary totals (taxable base, IGV, payable total) are quantized to 2 decimal places.
4. **AI Safety & Mandatory HITL:** LLMs are restricted to structured intent extraction (JSON *Structured Outputs*). AI components must **never** calculate monetary totals, sign XML documents, or trigger SUNAT transmissions autonomously. Explicit human confirmation is required before every emission.
5. **Compliance Gate (No-CDR, No-PDF):** Never unlock, generate, or share customer-facing PDFs or QR receipts until SUNAT returns a verifiable accepted CDR (`ResponseCode 0`).
6. **Public Repository & Secrets Hygiene:** Never commit `.env` files, `.pfx`/`.p12`/`.pem`/`.key`/`.crt` certificates, SOL credentials, or real taxpayer XML/CDR/ZIP artifacts. Use `.env.example` with placeholders only.
7. **Quality Gate:** Every change must pass all CI checks before completion or merge:
   - `ruff check .`
   - `mypy src`
   - `pytest --cov=src/solia/domain --cov-fail-under=85`
