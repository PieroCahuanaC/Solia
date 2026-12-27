# ADR-0004: XMLDSig RSA-SHA256 Signing with `signxml 5.x` and Bundled Local SUNAT WSDLs

- **Status:** Accepted
- **Date:** 2026-12-27
- **Deciders:** Piero Cahuana

## Context and Problem Statement

During live integration testing of Solia's pure-Python SUNAT adapter (`SignXmlSigner` and `ZeepSunatGateway`) against SUNAT Beta (`SEE del Contribuyente`), two real-world protocol constraints surfaced:

1. **XMLDSig SHA-1 Deprecation in `signxml 5.x`:** Legacy SUNAT UBL 2.1 tutorials specify `RSA-SHA1` / `SHA-1` for XMLDSig signatures. However, `signxml 5.x` strictly prohibits SHA-1 signing at both initialization and `sign()` execution time (`InvalidInput: SHA1-based algorithms are not supported for signing`).
2. **Remote SUNAT WSDL `401 Unauthorized` on Nested Imports:** Fetching SUNAT's remote WSDL (`https://e-beta.sunat.gob.pe/ol-ti-itcpfegem-beta/billService?wsdl`) causes `zeep` to follow `<wsdl:import location="billService?ns1.wsdl"/>`. SUNAT Beta's WebLogic server rejects unauthenticated GET requests for `?ns1.wsdl` with `HTTP 401 Unauthorized`, breaking SOAP client initialization before any `sendBill` payload can be transmitted.

## Decision Drivers

- **Cryptographic security & modern dependency hygiene:** Stay on maintained `signxml >= 5.x` and `cryptography` releases without pinning deprecated versions or monkey-patching security checks.
- **Deterministic, low-latency SOAP initialization:** Eliminate runtime WSDL HTTP round-trips and immunity against SUNAT WSDL endpoint glitches.
- **SUNAT UBL 2.1 compliance:** Maintain `ResponseCode 0` acceptance with zero observations across Factura (`01`), Boleta (`03`), and Credit Note (`07`).

## Considered Options

### Signing Algorithm
1. **Pin `signxml < 5.0` or monkey-patch `signxml` internals to force `RSA-SHA1`.**
2. **Use `RSA-SHA256` / `SHA-256` with `signxml 5.x` and Canonical XML 1.0 (`C14N 1.0`).**

### WSDL Resolution
1. **Fetch remote `?wsdl` over HTTPS at runtime with custom HTTP headers/retries.**
2. **Bundle minimal local WSDL files (`billService.wsdl` and `billConsultService.wsdl`) in the package and bind target endpoint URLs dynamically via `zeep`'s `create_service()`.**

## Decision Outcome

**Chosen options:**
1. **`RSA-SHA256` / `SHA-256` with `signxml 5.x` (Enveloped, C14N 1.0, `Id="SignSUNAT"`).** Live tests against SUNAT Beta confirmed that SUNAT's validator accepts `RSA-SHA256` / `SHA-256` signatures with `ResponseCode 0` and zero observations.
2. **Bundled local WSDLs (`src/solia/infrastructure/sunat/wsdl/billService.wsdl` and `billConsultService.wsdl`).** `ZeepSunatGateway` loads the static WSDL from disk and dynamically binds the SOAP service to the configured Beta or Production endpoint URL.

### Consequences & Trade-offs

- **Positive:**
  - Modern, collision-resistant SHA-256 digital signatures with zero monkey-patching of `signxml`.
  - Complete elimination of SUNAT Beta's `401 Unauthorized` nested-WSDL failure.
  - Faster SOAP calls (no redundant HTTP GETs for WSDL/XSD schemas on client startup) and simpler offline unit testing.
- **Negative / Risk:**
  - SUNAT Beta's signature verifier can occasionally be slightly more permissive than SUNAT Production (`e-factura.sunat.gob.pe`).
  - If SUNAT ever changes the SOAP operation signature of `billService` or `billConsultService`, the bundled local WSDL files must be updated manually.
- **Production Verification Checkpoint:**
  - Before enabling real Production emissions for the first taxpayer RUC, execute a smoke test with a real CA-issued `.pfx` certificate against SUNAT Homologation / Production to confirm `RSA-SHA256` acceptance with `ResponseCode 0`. Because `SignXmlSigner` sits behind `XmlSignerPort`, adjusting the signing adapter requires zero changes to domain or application code.
