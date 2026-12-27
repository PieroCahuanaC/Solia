"""Unit tests for domain receipt models: Boleta threshold and Credit Note invariants."""

from datetime import date, time
from decimal import Decimal

import pytest

from solia.domain import (
    BOLETA_DNI_THRESHOLD,
    DEFAULT_CANCELLATION_REASON,
    CompanyProfile,
    CreditNoteReasonCode,
    Customer,
    CustomerIdType,
    DocumentType,
    DomainValidationError,
    LineItemInput,
    Receipt,
    ReceiptStatus,
    ReceiptTotals,
    calculate_receipt_totals,
    create_cancellation_credit_note,
)


def _sample_company() -> CompanyProfile:
    return CompanyProfile(
        ruc="20000000001",
        legal_name="SOLIA TEST S.A.C.",
        trade_name="SOLIA",
        ubigeo="150101",
        address="AV. LARCO 123",
        department="LIMA",
        province="LIMA",
        district="MIRAFLORES",
    )


def _totals_for_amount(total_incl_igv: str) -> ReceiptTotals:
    return calculate_receipt_totals(
        [
            LineItemInput(
                description="Wooden table",
                quantity=Decimal("1"),
                unit_price=Decimal(total_incl_igv),
                igv_included=True,
            )
        ]
    )


class TestCustomerAndCompanyValidation:
    """Verify strict digit and non-empty validation on company and customer value objects."""

    def test_invalid_ruc_length_raises_error(self) -> None:
        with pytest.raises(DomainValidationError, match="11 numeric digits"):
            Customer(
                id_type=CustomerIdType.RUC,
                id_number="20601234",
                legal_name="BAD RUC S.A.C.",
            )

    def test_invalid_dni_non_digits_raises_error(self) -> None:
        with pytest.raises(DomainValidationError, match="8 numeric digits"):
            Customer(
                id_type=CustomerIdType.DNI,
                id_number="1234ABCD",
                legal_name="BAD DNI",
            )

    def test_anonymous_customer_allows_dash(self) -> None:
        customer = Customer(
            id_type=CustomerIdType.NONE,
            id_number="-",
            legal_name="CLIENTE VARIOS",
        )
        assert customer.id_type == CustomerIdType.NONE
        assert customer.id_number == "-"


class TestBoletaDniThreshold:
    """Verify SUNAT Boleta (03) 700.00 PEN customer identification rules."""

    def test_boleta_below_700_allows_anonymous_customer(self) -> None:
        boleta = Receipt(
            document_type=DocumentType.BOLETA,
            series="B001",
            correlative=2,
            issue_date=date(2026, 12, 27),
            issue_time=time(9, 0, 0),
            company=_sample_company(),
            customer=Customer(
                id_type=CustomerIdType.NONE,
                id_number="-",
                legal_name="CLIENTE VARIOS",
            ),
            totals=_totals_for_amount("699.99"),
        )
        assert boleta.totals.payable_total < BOLETA_DNI_THRESHOLD
        assert boleta.sunat_filename == "20000000001-03-B001-2"
        assert boleta.reference_document_number is None

    @pytest.mark.parametrize("amount", ["700.00", "700.01", "1500.00"])
    def test_boleta_at_or_above_700_rejects_anonymous_customer(self, amount: str) -> None:
        with pytest.raises(DomainValidationError, match=r"700\.00 PEN"):
            Receipt(
                document_type=DocumentType.BOLETA,
                series="B001",
                correlative=3,
                issue_date=date(2026, 12, 27),
                issue_time=time(9, 0, 0),
                company=_sample_company(),
                customer=Customer(
                    id_type=CustomerIdType.NONE,
                    id_number="-",
                    legal_name="CLIENTE VARIOS",
                ),
                totals=_totals_for_amount(amount),
            )

    @pytest.mark.parametrize(
        ("id_type", "id_number"),
        [
            (CustomerIdType.DNI, "12345678"),
            (CustomerIdType.RUC, "20601234567"),
        ],
    )
    def test_boleta_at_or_above_700_accepts_dni_or_ruc(
        self,
        id_type: CustomerIdType,
        id_number: str,
    ) -> None:
        boleta = Receipt(
            document_type=DocumentType.BOLETA,
            series="B001",
            correlative=4,
            issue_date=date(2026, 12, 27),
            issue_time=time(9, 0, 0),
            company=_sample_company(),
            customer=Customer(
                id_type=id_type,
                id_number=id_number,
                legal_name="IDENTIFIED BUYER",
            ),
            totals=_totals_for_amount("700.00"),
        )
        assert boleta.totals.payable_total == Decimal("700.00")


class TestSeriesAndCorrelativeInvariants:
    """Verify series length, prefix matching, and correlative positivity."""

    def test_invalid_series_length_raises_error(self) -> None:
        with pytest.raises(DomainValidationError, match="4 characters"):
            Receipt(
                document_type=DocumentType.FACTURA,
                series="F01",
                correlative=1,
                issue_date=date(2026, 12, 27),
                issue_time=time(9, 0, 0),
                company=_sample_company(),
                customer=Customer(CustomerIdType.RUC, "20601234567", "ACME S.A.C."),
                totals=_totals_for_amount("100.00"),
            )

    def test_factura_rejects_boleta_series(self) -> None:
        with pytest.raises(DomainValidationError, match="start with 'F'"):
            Receipt(
                document_type=DocumentType.FACTURA,
                series="B001",
                correlative=1,
                issue_date=date(2026, 12, 27),
                issue_time=time(9, 0, 0),
                company=_sample_company(),
                customer=Customer(CustomerIdType.RUC, "20601234567", "ACME S.A.C."),
                totals=_totals_for_amount("100.00"),
            )

    def test_boleta_rejects_factura_series(self) -> None:
        with pytest.raises(DomainValidationError, match="start with 'B'"):
            Receipt(
                document_type=DocumentType.BOLETA,
                series="F001",
                correlative=1,
                issue_date=date(2026, 12, 27),
                issue_time=time(9, 0, 0),
                company=_sample_company(),
                customer=Customer(CustomerIdType.DNI, "12345678", "JUAN PEREZ"),
                totals=_totals_for_amount("100.00"),
            )

    @pytest.mark.parametrize("bad_correlative", [0, -5, True])
    def test_invalid_correlative_raises_error(self, bad_correlative: int) -> None:
        with pytest.raises(DomainValidationError, match="positive integer"):
            Receipt(
                document_type=DocumentType.FACTURA,
                series="F001",
                correlative=bad_correlative,
                issue_date=date(2026, 12, 27),
                issue_time=time(9, 0, 0),
                company=_sample_company(),
                customer=Customer(CustomerIdType.RUC, "20601234567", "ACME S.A.C."),
                totals=_totals_for_amount("100.00"),
            )


class TestCreditNoteInvariants:
    """Verify UC-06 Credit Note (07) factory and direct validation rules."""

    def test_create_cancellation_credit_note_from_accepted_factura(self) -> None:
        accepted_factura = Receipt(
            document_type=DocumentType.FACTURA,
            series="F001",
            correlative=15,
            issue_date=date(2026, 12, 26),
            issue_time=time(10, 0, 0),
            company=_sample_company(),
            customer=Customer(CustomerIdType.RUC, "20601234567", "ACME S.A.C."),
            totals=_totals_for_amount("1500.00"),
            status=ReceiptStatus.ACCEPTED,
            sunat_code="0",
        )

        credit_note = create_cancellation_credit_note(
            original=accepted_factura,
            series="FC01",
            correlative=1,
            issue_date=date(2026, 12, 27),
            issue_time=time(11, 0, 0),
        )

        assert credit_note.document_type == DocumentType.CREDIT_NOTE
        assert credit_note.status == ReceiptStatus.DRAFT
        assert credit_note.sunat_filename == "20000000001-07-FC01-1"
        assert credit_note.reference_document_type == DocumentType.FACTURA
        assert credit_note.reference_document_number == "F001-15"
        assert credit_note.credit_note_reason_code == CreditNoteReasonCode.CANCELLATION
        assert credit_note.credit_note_reason_description == DEFAULT_CANCELLATION_REASON
        assert credit_note.totals == accepted_factura.totals

    def test_create_cancellation_credit_note_from_accepted_boleta(self) -> None:
        accepted_boleta = Receipt(
            document_type=DocumentType.BOLETA,
            series="B001",
            correlative=7,
            issue_date=date(2026, 12, 26),
            issue_time=time(10, 0, 0),
            company=_sample_company(),
            customer=Customer(CustomerIdType.DNI, "12345678", "MARIA LOPEZ"),
            totals=_totals_for_amount("500.00"),
            status=ReceiptStatus.ACCEPTED,
            sunat_code="0",
        )

        credit_note = create_cancellation_credit_note(
            original=accepted_boleta,
            series="BC01",
            correlative=1,
            issue_date=date(2026, 12, 27),
            issue_time=time(11, 0, 0),
            reason_description="Anulacion solicitada por el cliente",
        )

        assert credit_note.series == "BC01"
        assert credit_note.reference_document_type == DocumentType.BOLETA
        assert credit_note.reference_document_number == "B001-7"
        assert credit_note.credit_note_reason_description == "Anulacion solicitada por el cliente"

    @pytest.mark.parametrize(
        "bad_status",
        [
            ReceiptStatus.DRAFT,
            ReceiptStatus.SIGNING,
            ReceiptStatus.SENDING,
            ReceiptStatus.REJECTED,
            ReceiptStatus.PENDING_VERIFICATION,
        ],
    )
    def test_cannot_void_non_accepted_receipt(self, bad_status: ReceiptStatus) -> None:
        receipt = Receipt(
            document_type=DocumentType.FACTURA,
            series="F001",
            correlative=1,
            issue_date=date(2026, 12, 26),
            issue_time=time(10, 0, 0),
            company=_sample_company(),
            customer=Customer(CustomerIdType.RUC, "20601234567", "ACME S.A.C."),
            totals=_totals_for_amount("100.00"),
            status=bad_status,
        )

        with pytest.raises(DomainValidationError, match="Only ACCEPTED receipts"):
            create_cancellation_credit_note(
                original=receipt,
                series="FC01",
                correlative=1,
                issue_date=date(2026, 12, 27),
                issue_time=time(11, 0, 0),
            )

    def test_cannot_void_a_credit_note(self) -> None:
        accepted_cn = Receipt(
            document_type=DocumentType.CREDIT_NOTE,
            series="FC01",
            correlative=1,
            issue_date=date(2026, 12, 26),
            issue_time=time(10, 0, 0),
            company=_sample_company(),
            customer=Customer(CustomerIdType.RUC, "20601234567", "ACME S.A.C."),
            totals=_totals_for_amount("100.00"),
            status=ReceiptStatus.ACCEPTED,
            reference_document_type=DocumentType.FACTURA,
            reference_series="F001",
            reference_correlative=1,
        )

        with pytest.raises(DomainValidationError, match="Only Factura"):
            create_cancellation_credit_note(
                original=accepted_cn,
                series="FC01",
                correlative=2,
                issue_date=date(2026, 12, 27),
                issue_time=time(11, 0, 0),
            )

    def test_credit_note_defaults_reason_when_omitted(self) -> None:
        cn = Receipt(
            document_type=DocumentType.CREDIT_NOTE,
            series="FC01",
            correlative=1,
            issue_date=date(2026, 12, 27),
            issue_time=time(11, 0, 0),
            company=_sample_company(),
            customer=Customer(CustomerIdType.RUC, "20601234567", "ACME S.A.C."),
            totals=_totals_for_amount("100.00"),
            reference_document_type=DocumentType.FACTURA,
            reference_series="F001",
            reference_correlative=1,
        )
        assert cn.credit_note_reason_code == CreditNoteReasonCode.CANCELLATION
        assert cn.credit_note_reason_description == DEFAULT_CANCELLATION_REASON

    def test_credit_note_series_prefix_mismatch_raises_error(self) -> None:
        with pytest.raises(DomainValidationError, match="starting with 'F'"):
            Receipt(
                document_type=DocumentType.CREDIT_NOTE,
                series="BC01",
                correlative=1,
                issue_date=date(2026, 12, 27),
                issue_time=time(11, 0, 0),
                company=_sample_company(),
                customer=Customer(CustomerIdType.RUC, "20601234567", "ACME S.A.C."),
                totals=_totals_for_amount("100.00"),
                reference_document_type=DocumentType.FACTURA,
                reference_series="F001",
                reference_correlative=1,
            )

        with pytest.raises(DomainValidationError, match="starting with 'B'"):
            Receipt(
                document_type=DocumentType.CREDIT_NOTE,
                series="FC01",
                correlative=1,
                issue_date=date(2026, 12, 27),
                issue_time=time(11, 0, 0),
                company=_sample_company(),
                customer=Customer(CustomerIdType.DNI, "12345678", "JUAN PEREZ"),
                totals=_totals_for_amount("100.00"),
                reference_document_type=DocumentType.BOLETA,
                reference_series="B001",
                reference_correlative=1,
            )

    def test_credit_note_missing_or_invalid_reference_fields_raise_error(self) -> None:
        common = dict(
            document_type=DocumentType.CREDIT_NOTE,
            series="FC01",
            correlative=1,
            issue_date=date(2026, 12, 27),
            issue_time=time(11, 0, 0),
            company=_sample_company(),
            customer=Customer(CustomerIdType.RUC, "20601234567", "ACME S.A.C."),
            totals=_totals_for_amount("100.00"),
        )
        with pytest.raises(DomainValidationError, match="reference_document_type"):
            Receipt(**common)
        with pytest.raises(DomainValidationError, match="reference_series"):
            Receipt(**common, reference_document_type=DocumentType.FACTURA)
        with pytest.raises(DomainValidationError, match="4 characters"):
            Receipt(
                **common,
                reference_document_type=DocumentType.FACTURA,
                reference_series="F01",
                reference_correlative=1,
            )
        with pytest.raises(DomainValidationError, match="reference_correlative"):
            Receipt(
                **common,
                reference_document_type=DocumentType.FACTURA,
                reference_series="F001",
                reference_correlative=0,
            )
        with pytest.raises(DomainValidationError, match="Referenced Factura series"):
            Receipt(
                **common,
                reference_document_type=DocumentType.FACTURA,
                reference_series="B001",
                reference_correlative=1,
            )
        with pytest.raises(DomainValidationError, match="Referenced Boleta series"):
            Receipt(
                document_type=DocumentType.CREDIT_NOTE,
                series="BC01",
                correlative=1,
                issue_date=date(2026, 12, 27),
                issue_time=time(11, 0, 0),
                company=_sample_company(),
                customer=Customer(CustomerIdType.DNI, "12345678", "JUAN PEREZ"),
                totals=_totals_for_amount("100.00"),
                reference_document_type=DocumentType.BOLETA,
                reference_series="F001",
                reference_correlative=1,
            )
        with pytest.raises(DomainValidationError, match="credit_note_reason_description"):
            Receipt(
                **common,
                reference_document_type=DocumentType.FACTURA,
                reference_series="F001",
                reference_correlative=1,
                credit_note_reason_description="   ",
            )
