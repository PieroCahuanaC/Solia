"""Live integration tests against SUNAT Beta SEE del Contribuyente SOAP endpoint."""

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
    create_cancellation_credit_note,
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


def _beta_company() -> CompanyProfile:
    return CompanyProfile(
        ruc="20000000001",
        legal_name="SOLIA BETA ENTERPRISE S.A.C.",
        trade_name="SOLIA BETA",
        ubigeo="150101",
        address="AV. JAVIER PRADO ESTE 1234",
        department="LIMA",
        province="LIMA",
        district="LIMA",
    )


def _build_use_case() -> IssueReceiptUseCase:
    return IssueReceiptUseCase(
        xml_renderer=JinjaUblXmlRenderer(),
        xml_signer=SignXmlSigner(),
        sunat_gateway=ZeepSunatGateway(),
    )


@pytest.fixture(scope="module")
def beta_pfx() -> tuple[bytes, str]:
    """Create one in-memory self-signed PKCS#12 bundle shared across Beta tests."""
    password = "solia-beta-temp-pass"
    return _generate_in_memory_self_signed_pfx(password), password


@pytest.mark.integration
def test_issue_factura_against_sunat_beta_returns_response_code_zero(
    beta_pfx: tuple[bytes, str],
) -> None:
    """Issue a live Factura F001-1 (10 x 150.00 PEN) to SUNAT Beta and verify CDR code 0."""
    pfx_bytes, pfx_password = beta_pfx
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
        company=_beta_company(),
        customer=Customer(
            id_type=CustomerIdType.RUC,
            id_number="20601234567",
            legal_name="CLIENTE PRUEBA BETA S.A.C.",
        ),
        totals=totals,
    )

    result = _build_use_case().execute(
        receipt=draft,
        pfx_bytes=pfx_bytes,
        pfx_password=pfx_password,
        sol_user="MODDATOS",
        sol_password="moddatos",
    )

    print(
        f"\n[Factura F001-1] Status: {result.receipt.status.value} "
        f"| Code: {result.receipt.sunat_code}"
    )
    print(f"[Factura F001-1] Description: {result.receipt.sunat_description}")
    print(f"[Factura F001-1] DigestValue: {result.receipt.digest_value}")

    assert result.receipt.status == ReceiptStatus.ACCEPTED, (
        f"Expected ACCEPTED, got {result.receipt.status.value} "
        f"(code={result.receipt.sunat_code}, desc={result.receipt.sunat_description})"
    )
    assert result.receipt.sunat_code == "0"
    assert result.receipt.digest_value is not None
    assert result.cdr_xml_bytes is not None


@pytest.mark.integration
def test_issue_boleta_with_dni_against_sunat_beta_returns_response_code_zero(
    beta_pfx: tuple[bytes, str],
) -> None:
    """Issue a live Boleta B001-1 with DNI (1 x 500.00 PEN) to SUNAT Beta."""
    pfx_bytes, pfx_password = beta_pfx
    totals = calculate_receipt_totals(
        [
            LineItemInput(
                description="Escritorio ejecutivo de melamina",
                quantity=Decimal("1"),
                unit_price=Decimal("500.00"),
                igv_included=True,
            )
        ]
    )
    draft = Receipt(
        document_type=DocumentType.BOLETA,
        series="B001",
        correlative=1,
        issue_date=date.today(),
        issue_time=time(12, 5, 0),
        company=_beta_company(),
        customer=Customer(
            id_type=CustomerIdType.DNI,
            id_number="12345678",
            legal_name="JUAN PEREZ GARCIA",
        ),
        totals=totals,
    )

    result = _build_use_case().execute(
        receipt=draft,
        pfx_bytes=pfx_bytes,
        pfx_password=pfx_password,
        sol_user="MODDATOS",
        sol_password="moddatos",
    )

    print(
        f"\n[Boleta B001-1] Status: {result.receipt.status.value} "
        f"| Code: {result.receipt.sunat_code}"
    )
    print(f"[Boleta B001-1] Description: {result.receipt.sunat_description}")
    print(f"[Boleta B001-1] DigestValue: {result.receipt.digest_value}")

    assert result.receipt.status == ReceiptStatus.ACCEPTED, (
        f"Expected ACCEPTED, got {result.receipt.status.value} "
        f"(code={result.receipt.sunat_code}, desc={result.receipt.sunat_description})"
    )
    assert result.receipt.sunat_code == "0"
    assert result.receipt.digest_value is not None
    assert result.cdr_xml_bytes is not None


@pytest.mark.integration
def test_issue_anonymous_boleta_against_sunat_beta_returns_response_code_zero(
    beta_pfx: tuple[bytes, str],
) -> None:
    """Issue a live anonymous Boleta B001-2 (< 700.00 PEN: 1 x 70.00 PEN) to SUNAT Beta."""
    pfx_bytes, pfx_password = beta_pfx
    totals = calculate_receipt_totals(
        [
            LineItemInput(
                description="Mesa de madera",
                quantity=Decimal("1"),
                unit_price=Decimal("70.00"),
                igv_included=True,
            )
        ]
    )
    draft = Receipt(
        document_type=DocumentType.BOLETA,
        series="B001",
        correlative=2,
        issue_date=date.today(),
        issue_time=time(12, 10, 0),
        company=_beta_company(),
        customer=Customer(
            id_type=CustomerIdType.NONE,
            id_number="-",
            legal_name="CLIENTE VARIOS",
        ),
        totals=totals,
    )

    result = _build_use_case().execute(
        receipt=draft,
        pfx_bytes=pfx_bytes,
        pfx_password=pfx_password,
        sol_user="MODDATOS",
        sol_password="moddatos",
    )

    print(
        f"\n[Boleta B001-2] Status: {result.receipt.status.value} "
        f"| Code: {result.receipt.sunat_code}"
    )
    print(f"[Boleta B001-2] Description: {result.receipt.sunat_description}")
    print(f"[Boleta B001-2] DigestValue: {result.receipt.digest_value}")

    assert result.receipt.status == ReceiptStatus.ACCEPTED, (
        f"Expected ACCEPTED, got {result.receipt.status.value} "
        f"(code={result.receipt.sunat_code}, desc={result.receipt.sunat_description})"
    )
    assert result.receipt.sunat_code == "0"
    assert result.receipt.digest_value is not None
    assert result.cdr_xml_bytes is not None


@pytest.mark.integration
def test_issue_cancellation_credit_note_against_sunat_beta_returns_response_code_zero(
    beta_pfx: tuple[bytes, str],
) -> None:
    """Issue a live Credit Note FC01-1 voiding Factura F001-1 (reason 01) to SUNAT Beta."""
    pfx_bytes, pfx_password = beta_pfx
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
    accepted_factura = Receipt(
        document_type=DocumentType.FACTURA,
        series="F001",
        correlative=1,
        issue_date=date.today(),
        issue_time=time(12, 0, 0),
        company=_beta_company(),
        customer=Customer(
            id_type=CustomerIdType.RUC,
            id_number="20601234567",
            legal_name="CLIENTE PRUEBA BETA S.A.C.",
        ),
        totals=totals,
        status=ReceiptStatus.ACCEPTED,
        sunat_code="0",
    )
    credit_note = create_cancellation_credit_note(
        original=accepted_factura,
        series="FC01",
        correlative=1,
        issue_date=date.today(),
        issue_time=time(12, 15, 0),
    )

    result = _build_use_case().execute(
        receipt=credit_note,
        pfx_bytes=pfx_bytes,
        pfx_password=pfx_password,
        sol_user="MODDATOS",
        sol_password="moddatos",
    )

    print(
        f"\n[CreditNote FC01-1] Status: {result.receipt.status.value} "
        f"| Code: {result.receipt.sunat_code}"
    )
    print(f"[CreditNote FC01-1] Description: {result.receipt.sunat_description}")
    print(f"[CreditNote FC01-1] DigestValue: {result.receipt.digest_value}")

    assert result.receipt.status == ReceiptStatus.ACCEPTED, (
        f"Expected ACCEPTED, got {result.receipt.status.value} "
        f"(code={result.receipt.sunat_code}, desc={result.receipt.sunat_description})"
    )
    assert result.receipt.sunat_code == "0"
    assert result.receipt.digest_value is not None
    assert result.cdr_xml_bytes is not None


@pytest.mark.integration
def test_issue_cancellation_credit_note_for_boleta_with_dni_against_sunat_beta(
    beta_pfx: tuple[bytes, str],
) -> None:
    """Emit Boleta B001-10 (DNI) then void it with Credit Note BC01-1 (reason 01) on SUNAT Beta."""
    pfx_bytes, pfx_password = beta_pfx
    totals = calculate_receipt_totals(
        [
            LineItemInput(
                description="COMODA DE MELAMINA 1.20M CON ESPEJO",
                quantity=Decimal("1"),
                unit_price=Decimal("360.00"),
                igv_included=True,
            )
        ]
    )
    boleta_draft = Receipt(
        document_type=DocumentType.BOLETA,
        series="B001",
        correlative=10,
        issue_date=date.today(),
        issue_time=time(12, 20, 0),
        company=_beta_company(),
        customer=Customer(
            id_type=CustomerIdType.DNI,
            id_number="12345678",
            legal_name="JUAN PEREZ GARCIA",
        ),
        totals=totals,
    )
    use_case = _build_use_case()
    boleta_result = use_case.execute(
        receipt=boleta_draft,
        pfx_bytes=pfx_bytes,
        pfx_password=pfx_password,
        sol_user="MODDATOS",
        sol_password="moddatos",
    )
    assert boleta_result.receipt.status == ReceiptStatus.ACCEPTED, (
        f"Boleta B001-10 failed: code={boleta_result.receipt.sunat_code}, "
        f"desc={boleta_result.receipt.sunat_description}"
    )
    assert boleta_result.receipt.sunat_code == "0"

    credit_note = create_cancellation_credit_note(
        original=boleta_result.receipt,
        series="BC01",
        correlative=1,
        issue_date=date.today(),
        issue_time=time(12, 25, 0),
        reason_description="ANULACION DE LA OPERACION",
    )
    cn_result = use_case.execute(
        receipt=credit_note,
        pfx_bytes=pfx_bytes,
        pfx_password=pfx_password,
        sol_user="MODDATOS",
        sol_password="moddatos",
    )

    print(
        f"\n[CreditNote BC01-1 (DNI)] Status: {cn_result.receipt.status.value} "
        f"| Code: {cn_result.receipt.sunat_code}"
    )
    print(f"[CreditNote BC01-1 (DNI)] Description: {cn_result.receipt.sunat_description}")
    print(f"[CreditNote BC01-1 (DNI)] Notes: {cn_result.receipt.sunat_notes}")
    print(f"[CreditNote BC01-1 (DNI)] DigestValue: {cn_result.receipt.digest_value}")

    assert cn_result.receipt.status == ReceiptStatus.ACCEPTED, (
        f"Expected ACCEPTED for BC01-1 (DNI), got {cn_result.receipt.status.value} "
        f"(code={cn_result.receipt.sunat_code}, desc={cn_result.receipt.sunat_description})"
    )
    assert cn_result.receipt.sunat_code == "0"
    assert cn_result.receipt.digest_value is not None
    assert cn_result.cdr_xml_bytes is not None


@pytest.mark.integration
def test_issue_cancellation_credit_note_for_anonymous_boleta_against_sunat_beta(
    beta_pfx: tuple[bytes, str],
) -> None:
    """Emit anonymous Boleta B001-11 (-) then void it with Credit Note BC01-2 on SUNAT Beta."""
    pfx_bytes, pfx_password = beta_pfx
    totals = calculate_receipt_totals(
        [
            LineItemInput(
                description="SILLA DE METAL",
                quantity=Decimal("2"),
                unit_price=Decimal("55.00"),
                igv_included=True,
            )
        ]
    )
    boleta_draft = Receipt(
        document_type=DocumentType.BOLETA,
        series="B001",
        correlative=11,
        issue_date=date.today(),
        issue_time=time(12, 30, 0),
        company=_beta_company(),
        customer=Customer(
            id_type=CustomerIdType.NONE,
            id_number="-",
            legal_name="CLIENTE VARIOS",
        ),
        totals=totals,
    )
    use_case = _build_use_case()
    boleta_result = use_case.execute(
        receipt=boleta_draft,
        pfx_bytes=pfx_bytes,
        pfx_password=pfx_password,
        sol_user="MODDATOS",
        sol_password="moddatos",
    )
    assert boleta_result.receipt.status == ReceiptStatus.ACCEPTED, (
        f"Boleta B001-11 failed: code={boleta_result.receipt.sunat_code}, "
        f"desc={boleta_result.receipt.sunat_description}"
    )
    assert boleta_result.receipt.sunat_code == "0"

    credit_note = create_cancellation_credit_note(
        original=boleta_result.receipt,
        series="BC01",
        correlative=2,
        issue_date=date.today(),
        issue_time=time(12, 35, 0),
        reason_description="ANULACION DE LA OPERACION",
    )
    cn_result = use_case.execute(
        receipt=credit_note,
        pfx_bytes=pfx_bytes,
        pfx_password=pfx_password,
        sol_user="MODDATOS",
        sol_password="moddatos",
    )

    print(
        f"\n[CreditNote BC01-2 (ANON)] Status: {cn_result.receipt.status.value} "
        f"| Code: {cn_result.receipt.sunat_code}"
    )
    print(f"[CreditNote BC01-2 (ANON)] Description: {cn_result.receipt.sunat_description}")
    print(f"[CreditNote BC01-2 (ANON)] Notes: {cn_result.receipt.sunat_notes}")
    print(f"[CreditNote BC01-2 (ANON)] DigestValue: {cn_result.receipt.digest_value}")

    assert cn_result.receipt.status == ReceiptStatus.ACCEPTED, (
        f"Expected ACCEPTED for BC01-2 (ANON), got {cn_result.receipt.status.value} "
        f"(code={cn_result.receipt.sunat_code}, desc={cn_result.receipt.sunat_description})"
    )
    assert cn_result.receipt.sunat_code == "0"
    assert cn_result.receipt.digest_value is not None
    assert cn_result.cdr_xml_bytes is not None
