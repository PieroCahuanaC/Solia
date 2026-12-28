"""Unit tests for IssueReceiptUseCase using fake hexagonal ports (UC-02 & UC-04)."""

from datetime import date, time
from decimal import Decimal

import pytest

from solia.application.ports.sunat import (
    SignedXmlResult,
    SunatResponse,
    SunatSubmissionOutcome,
)
from solia.application.use_cases.issue_receipt import IssueReceiptUseCase
from solia.domain import (
    CompanyProfile,
    Customer,
    CustomerIdType,
    DocumentType,
    DomainValidationError,
    InvalidStateTransitionError,
    LineItemInput,
    Receipt,
    ReceiptStatus,
    calculate_receipt_totals,
    can_generate_pdf,
)


class FakeXmlRenderer:
    """Offline fake implementation of XmlRendererPort."""

    def __init__(self) -> None:
        self.called_with: list[Receipt] = []

    def render(self, receipt: Receipt) -> str:
        self.called_with.append(receipt)
        return f"<Invoice><ID>{receipt.document_number}</ID></Invoice>"


class FakeXmlSigner:
    """Offline fake implementation of XmlSignerPort."""

    def __init__(self, digest_value: str = "FAKE_DIGEST_BASE64==") -> None:
        self._digest_value = digest_value

    def sign(self, xml_str: str, pfx_bytes: bytes, pfx_password: str) -> SignedXmlResult:
        return SignedXmlResult(
            xml_bytes=xml_str.encode("ISO-8859-1"),
            digest_value=self._digest_value,
        )


class FakeSunatGateway:
    """Offline fake implementation of SunatGatewayPort."""

    def __init__(self, response: SunatResponse) -> None:
        self._response = response
        self.last_filename_base: str | None = None

    def send_bill(
        self,
        filename_base: str,
        signed_xml_bytes: bytes,
        ruc: str,
        sol_user: str,
        sol_password: str,
        sunat_env: str = "beta",
    ) -> SunatResponse:
        del sunat_env
        self.last_filename_base = filename_base
        return self._response

    def get_status_cdr(
        self,
        ruc: str,
        document_type: str,
        series: str,
        correlative: int,
        sol_user: str,
        sol_password: str,
        sunat_env: str = "beta",
    ) -> SunatResponse:
        del sunat_env
        return self._response


def _build_draft_factura(status: ReceiptStatus = ReceiptStatus.DRAFT) -> Receipt:
    company = CompanyProfile(
        ruc="20000000001",
        legal_name="SOLIA TEST S.A.C.",
        trade_name="SOLIA",
        ubigeo="150101",
        address="AV. LARCO 123",
        department="LIMA",
        province="LIMA",
        district="MIRAFLORES",
    )
    customer = Customer(
        id_type=CustomerIdType.RUC,
        id_number="20601234567",
        legal_name="CLIENTE DEMO S.A.C.",
    )
    totals = calculate_receipt_totals(
        [
            LineItemInput(
                description="Office chair",
                quantity=Decimal("10"),
                unit_price=Decimal("150.00"),
                igv_included=True,
            )
        ]
    )
    return Receipt(
        document_type=DocumentType.FACTURA,
        series="F001",
        correlative=1,
        issue_date=date(2026, 12, 24),
        issue_time=time(10, 30, 0),
        company=company,
        customer=customer,
        totals=totals,
        status=status,
    )


class TestIssueReceiptUseCase:
    """Verify UC-02 (Accepted/Rejected) and UC-04 (Timeout -> PENDING_VERIFICATION)."""

    def test_uc02_successful_issuance_transitions_to_accepted_and_unlocks_pdf(self) -> None:
        renderer = FakeXmlRenderer()
        signer = FakeXmlSigner(digest_value="ABC123DIGEST==")
        gateway = FakeSunatGateway(
            SunatResponse(
                outcome=SunatSubmissionOutcome.ACCEPTED,
                code="0",
                description="La Factura numero F001-1, ha sido aceptada",
                notes=(),
                cdr_xml_bytes=b"<ApplicationResponse/>",
            )
        )
        use_case = IssueReceiptUseCase(renderer, signer, gateway)
        draft = _build_draft_factura()

        result = use_case.execute(
            receipt=draft,
            pfx_bytes=b"fake-pfx",
            pfx_password="secret",
            sol_user="MODDATOS",
            sol_password="moddatos",
        )

        assert gateway.last_filename_base == "20000000001-01-F001-1"
        assert result.receipt.status == ReceiptStatus.ACCEPTED
        assert result.receipt.sunat_code == "0"
        assert result.receipt.digest_value == "ABC123DIGEST=="
        assert result.cdr_xml_bytes == b"<ApplicationResponse/>"
        assert can_generate_pdf(result.receipt.status) is True

    def test_uc02_rejected_receipt_stores_error_and_keeps_pdf_locked(self) -> None:
        renderer = FakeXmlRenderer()
        signer = FakeXmlSigner()
        gateway = FakeSunatGateway(
            SunatResponse(
                outcome=SunatSubmissionOutcome.REJECTED,
                code="2017",
                description="El numero de RUC del receptor no existe",
                cdr_xml_bytes=None,
            )
        )
        use_case = IssueReceiptUseCase(renderer, signer, gateway)
        draft = _build_draft_factura()

        result = use_case.execute(
            receipt=draft,
            pfx_bytes=b"fake-pfx",
            pfx_password="secret",
            sol_user="MODDATOS",
            sol_password="moddatos",
        )

        assert result.receipt.status == ReceiptStatus.REJECTED
        assert result.receipt.sunat_code == "2017"
        assert result.cdr_xml_bytes is None
        assert can_generate_pdf(result.receipt.status) is False

    def test_uc04_timeout_transitions_to_pending_verification_and_keeps_pdf_locked(self) -> None:
        renderer = FakeXmlRenderer()
        signer = FakeXmlSigner()
        gateway = FakeSunatGateway(
            SunatResponse(
                outcome=SunatSubmissionOutcome.TIMEOUT,
                code=None,
                description="Read timed out",
            )
        )
        use_case = IssueReceiptUseCase(renderer, signer, gateway)
        draft = _build_draft_factura()

        result = use_case.execute(
            receipt=draft,
            pfx_bytes=b"fake-pfx",
            pfx_password="secret",
            sol_user="MODDATOS",
            sol_password="moddatos",
        )

        assert result.receipt.status == ReceiptStatus.PENDING_VERIFICATION
        assert result.receipt.sunat_code is None
        assert result.cdr_xml_bytes is None
        assert can_generate_pdf(result.receipt.status) is False

    def test_cannot_issue_non_draft_receipt(self) -> None:
        use_case = IssueReceiptUseCase(
            FakeXmlRenderer(),
            FakeXmlSigner(),
            FakeSunatGateway(
                SunatResponse(
                    outcome=SunatSubmissionOutcome.ACCEPTED,
                    code="0",
                    description="OK",
                )
            ),
        )
        already_accepted = _build_draft_factura(status=ReceiptStatus.ACCEPTED)

        with pytest.raises(InvalidStateTransitionError, match="Only DRAFT receipts"):
            use_case.execute(
                receipt=already_accepted,
                pfx_bytes=b"fake-pfx",
                pfx_password="secret",
                sol_user="MODDATOS",
                sol_password="moddatos",
            )


class TestReceiptModelInvariants:
    """Verify Factura/Boleta domain model validation rules."""

    def test_factura_rejects_dni_customer(self) -> None:
        draft = _build_draft_factura()
        dni_customer = Customer(
            id_type=CustomerIdType.DNI,
            id_number="12345678",
            legal_name="JUAN PEREZ",
        )
        with pytest.raises(DomainValidationError, match="11-digit RUC"):
            Receipt(
                document_type=DocumentType.FACTURA,
                series="F001",
                correlative=1,
                issue_date=draft.issue_date,
                issue_time=draft.issue_time,
                company=draft.company,
                customer=dni_customer,
                totals=draft.totals,
            )

    def test_boleta_accepts_dni_customer_and_builds_filename(self) -> None:
        draft = _build_draft_factura()
        dni_customer = Customer(
            id_type=CustomerIdType.DNI,
            id_number="12345678",
            legal_name="JUAN PEREZ",
        )
        boleta = Receipt(
            document_type=DocumentType.BOLETA,
            series="B001",
            correlative=42,
            issue_date=draft.issue_date,
            issue_time=draft.issue_time,
            company=draft.company,
            customer=dni_customer,
            totals=draft.totals,
        )
        assert boleta.sunat_filename == "20000000001-03-B001-42"
