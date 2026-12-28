"""Unit tests for ReconcileReceiptUseCase (UC-04 timeout recovery via getStatusCdr)."""

from datetime import date, time
from decimal import Decimal

import pytest

from solia.application.ports.sunat import SunatResponse, SunatSubmissionOutcome
from solia.application.use_cases.reconcile_receipt import ReconcileReceiptUseCase
from solia.domain import (
    CompanyProfile,
    Customer,
    CustomerIdType,
    DocumentType,
    InvalidStateTransitionError,
    LineItemInput,
    Receipt,
    ReceiptStatus,
    calculate_receipt_totals,
    can_generate_pdf,
)


class FakeConsultGateway:
    """Offline fake implementing SunatGatewayPort for reconciliation tests."""

    def __init__(self, response: SunatResponse) -> None:
        self._response = response
        self.last_query: tuple[str, str, str, int] | None = None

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
        raise AssertionError("send_bill should not be called during reconciliation.")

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
        self.last_query = (ruc, document_type, series, correlative)
        return self._response


def _build_receipt(status: ReceiptStatus) -> Receipt:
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
                quantity=Decimal("1"),
                unit_price=Decimal("150.00"),
                igv_included=True,
            )
        ]
    )
    return Receipt(
        document_type=DocumentType.FACTURA,
        series="F001",
        correlative=9,
        issue_date=date(2026, 12, 27),
        issue_time=time(10, 0, 0),
        company=company,
        customer=customer,
        totals=totals,
        status=status,
    )


class TestReconcileReceiptUseCase:
    """Verify UC-04 reconciliation outcomes and state guards."""

    def test_reconcile_recovers_accepted_cdr_and_unlocks_pdf(self) -> None:
        gateway = FakeConsultGateway(
            SunatResponse(
                outcome=SunatSubmissionOutcome.ACCEPTED,
                code="0",
                description="La Factura numero F001-9, ha sido aceptada",
                notes=("Observacion menor",),
                cdr_xml_bytes=b"<ApplicationResponse>CDR</ApplicationResponse>",
            )
        )
        use_case = ReconcileReceiptUseCase(gateway)
        pending = _build_receipt(ReceiptStatus.PENDING_VERIFICATION)

        result = use_case.execute(pending, sol_user="MODDATOS", sol_password="moddatos")

        assert gateway.last_query == ("20000000001", "01", "F001", 9)
        assert result.receipt.status == ReceiptStatus.ACCEPTED
        assert result.receipt.sunat_code == "0"
        assert result.receipt.sunat_notes == ("Observacion menor",)
        assert result.cdr_xml_bytes == b"<ApplicationResponse>CDR</ApplicationResponse>"
        assert can_generate_pdf(result.receipt.status) is True

    def test_reconcile_transitions_to_rejected_and_keeps_pdf_locked(self) -> None:
        gateway = FakeConsultGateway(
            SunatResponse(
                outcome=SunatSubmissionOutcome.REJECTED,
                code="0127",
                description="El comprobante no existe en SUNAT",
                cdr_xml_bytes=None,
            )
        )
        use_case = ReconcileReceiptUseCase(gateway)
        pending = _build_receipt(ReceiptStatus.PENDING_VERIFICATION)

        result = use_case.execute(pending, sol_user="MODDATOS", sol_password="moddatos")

        assert result.receipt.status == ReceiptStatus.REJECTED
        assert result.receipt.sunat_code == "0127"
        assert result.cdr_xml_bytes is None
        assert can_generate_pdf(result.receipt.status) is False

    def test_reconcile_timeout_keeps_receipt_pending_verification(self) -> None:
        gateway = FakeConsultGateway(
            SunatResponse(
                outcome=SunatSubmissionOutcome.TIMEOUT,
                code=None,
                description="Connection timed out",
            )
        )
        use_case = ReconcileReceiptUseCase(gateway)
        pending = _build_receipt(ReceiptStatus.PENDING_VERIFICATION)

        result = use_case.execute(pending, sol_user="MODDATOS", sol_password="moddatos")

        assert result.receipt.status == ReceiptStatus.PENDING_VERIFICATION
        assert result.receipt.sunat_description == "Connection timed out"
        assert result.cdr_xml_bytes is None
        assert can_generate_pdf(result.receipt.status) is False

    @pytest.mark.parametrize(
        "non_pending_status",
        [
            ReceiptStatus.DRAFT,
            ReceiptStatus.SIGNING,
            ReceiptStatus.SENDING,
            ReceiptStatus.ACCEPTED,
            ReceiptStatus.REJECTED,
        ],
    )
    def test_reconcile_rejects_non_pending_receipt(
        self,
        non_pending_status: ReceiptStatus,
    ) -> None:
        gateway = FakeConsultGateway(
            SunatResponse(
                outcome=SunatSubmissionOutcome.ACCEPTED,
                code="0",
                description="OK",
            )
        )
        use_case = ReconcileReceiptUseCase(gateway)
        receipt = _build_receipt(non_pending_status)

        with pytest.raises(InvalidStateTransitionError, match="Only PENDING_VERIFICATION"):
            use_case.execute(receipt, sol_user="MODDATOS", sol_password="moddatos")
