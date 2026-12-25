"""Live integration test against SUNAT Beta SEE del Contribuyente SOAP endpoint."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from solia.application.use_cases.issue_receipt import IssueReceiptUseCase
from solia.domain import (
    CompanyProfile,
    Customer,
    CustomerIdType,
    DocumentType,
    LineItemInput,
    Receipt,
    ReceiptStatus,
    calculate_receipt_totals,
)
from solia.infrastructure.sunat import (
    JinjaUblXmlRenderer,
    SignXmlSigner,
    ZeepSunatGateway,
)


def _generate_in_memory_self_signed_pfx(password: str) -> bytes:
    """Generate a temporary self-signed RSA-2048 PKCS#12 bundle purely in memory."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "PE"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "SOLIA BETA TEST"),
            x509.NameAttribute(NameOID.COMMON_NAME, "20000000001"),
        ]
    )
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(private_key, hashes.SHA256())
    )
    return pkcs12.serialize_key_and_certificates(
        name=b"solia-beta",
        key=private_key,
        cert=certificate,
        cas=None,
        encryption_algorithm=serialization.BestAvailableEncryption(password.encode("utf-8")),
    )


@pytest.mark.integration
def test_issue_factura_against_sunat_beta_returns_response_code_zero() -> None:
    """Issue a live Factura F001-1 (10 x 150.00 PEN) to SUNAT Beta and verify CDR code 0."""
    pfx_password = "solia-beta-temp-pass"
    pfx_bytes = _generate_in_memory_self_signed_pfx(pfx_password)

    company = CompanyProfile(
        ruc="20000000001",
        legal_name="SOLIA BETA ENTERPRISE S.A.C.",
        trade_name="SOLIA BETA",
        ubigeo="150101",
        address="AV. JAVIER PRADO ESTE 1234",
        department="LIMA",
        province="LIMA",
        district="LIMA",
    )
    customer = Customer(
        id_type=CustomerIdType.RUC,
        id_number="20601234567",
        legal_name="CLIENTE PRUEBA BETA S.A.C.",
    )
    totals = calculate_receipt_totals(
        [
            LineItemInput(
                description="Silla ergonomica de oficina",
                quantity=Decimal("10"),
                unit_price=Decimal("150.00"),
                igv_included=True,
            )
        ]
    )
    draft = Receipt(
        document_type=DocumentType.FACTURA,
        series="F001",
        correlative=1,
        issue_date=date.today(),
        issue_time=time(12, 0, 0),
        company=company,
        customer=customer,
        totals=totals,
    )

    use_case = IssueReceiptUseCase(
        xml_renderer=JinjaUblXmlRenderer(),
        xml_signer=SignXmlSigner(),
        sunat_gateway=ZeepSunatGateway(),
    )

    result = use_case.execute(
        receipt=draft,
        pfx_bytes=pfx_bytes,
        pfx_password=pfx_password,
        sol_user="MODDATOS",
        sol_password="moddatos",
    )

    print(f"\nSUNAT Status: {result.receipt.status.value}")
    print(f"SUNAT Code: {result.receipt.sunat_code}")
    print(f"SUNAT Description: {result.receipt.sunat_description}")
    print(f"SUNAT Notes: {result.receipt.sunat_notes}")
    print(f"DigestValue: {result.receipt.digest_value}")

    assert result.receipt.status == ReceiptStatus.ACCEPTED, (
        f"Expected ACCEPTED, got {result.receipt.status.value} "
        f"(code={result.receipt.sunat_code}, desc={result.receipt.sunat_description})"
    )
    assert result.receipt.sunat_code == "0"
    assert result.receipt.digest_value is not None
    assert result.cdr_xml_bytes is not None
