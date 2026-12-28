"""Unit tests for pure-Python FpdfReceiptRenderer (80mm ticket & A4 layouts)."""

from datetime import date, time
from decimal import Decimal

import pytest

from solia.application.ports.pdf import PdfFormat
from solia.domain import (
    CompanyProfile,
    Customer,
    CustomerIdType,
    DocumentType,
    LineItemInput,
    PdfGenerationNotAllowedError,
    Receipt,
    ReceiptStatus,
    calculate_receipt_totals,
    create_cancellation_credit_note,
)
from solia.infrastructure.pdf import FpdfReceiptRenderer


def _company() -> CompanyProfile:
    return CompanyProfile(
        ruc="20000000001",
        legal_name="MUEBLERÍA SOLÍA PERÚ S.A.C.",
        trade_name="SOLÍA MUEBLES",
        ubigeo="150101",
        address="AV. JOSÉ LARCO 456",
        department="LIMA",
        province="LIMA",
        district="MIRAFLORES",
    )


def _accepted_factura() -> Receipt:
    totals = calculate_receipt_totals(
        [
            LineItemInput(
                description="SILLA ERGONÓMICA EJECUTIVA",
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
        issue_date=date(2026, 12, 27),
        issue_time=time(10, 15, 0),
        company=_company(),
        customer=Customer(
            id_type=CustomerIdType.RUC,
            id_number="20601234567",
            legal_name="DISTRIBUIDORA ÑANDÚ S.A.C.",
        ),
        totals=totals,
        status=ReceiptStatus.ACCEPTED,
        digest_value="S/k5PgUTSl2YqS+kj8lfmixUaEvUZYvkhcV+6duxStk=",
    )


def _accepted_boleta_with_accents() -> Receipt:
    totals = calculate_receipt_totals(
        [
            LineItemInput(
                description="CÓMODA DE MELAMINA — EDICIÓN ESPECIAL ÑANDÚ",
                quantity=Decimal("1"),
                unit_price=Decimal("350.00"),
                igv_included=True,
            ),
            LineItemInput(
                description="ARMADO A DOMICILIO",
                quantity=Decimal("1"),
                unit_price=Decimal("40.00"),
                igv_included=True,
                unit_code="ZZ",
            ),
        ]
    )
    return Receipt(
        document_type=DocumentType.BOLETA,
        series="B001",
        correlative=12,
        issue_date=date(2026, 12, 27),
        issue_time=time(11, 20, 0),
        company=_company(),
        customer=Customer(
            id_type=CustomerIdType.DNI,
            id_number="12345678",
            legal_name="MARÍA JOSÉ PEÑA",
        ),
        totals=totals,
        status=ReceiptStatus.ACCEPTED,
        digest_value="BOLETA-DIGEST-VALUE==",
    )


def _accepted_credit_note() -> Receipt:
    factura = _accepted_factura()
    draft_cn = create_cancellation_credit_note(
        original=factura,
        series="FC01",
        correlative=1,
        issue_date=date(2026, 12, 27),
        issue_time=time(12, 0, 0),
        reason_description="ANULACIÓN DE LA OPERACIÓN",
    )
    return Receipt(
        document_type=draft_cn.document_type,
        series=draft_cn.series,
        correlative=draft_cn.correlative,
        issue_date=draft_cn.issue_date,
        issue_time=draft_cn.issue_time,
        company=draft_cn.company,
        customer=draft_cn.customer,
        totals=draft_cn.totals,
        status=ReceiptStatus.ACCEPTED,
        digest_value="CN-DIGEST-VALUE==",
        reference_document_type=draft_cn.reference_document_type,
        reference_series=draft_cn.reference_series,
        reference_correlative=draft_cn.reference_correlative,
        credit_note_reason_code=draft_cn.credit_note_reason_code,
        credit_note_reason_description=draft_cn.credit_note_reason_description,
    )


@pytest.mark.parametrize("pdf_format", [PdfFormat.TICKET_80MM, PdfFormat.A4])
@pytest.mark.parametrize(
    "receipt_factory",
    [_accepted_factura, _accepted_boleta_with_accents, _accepted_credit_note],
)
def test_fpdf_renderer_generates_valid_pdf_bytes_for_all_types_and_formats(
    pdf_format: PdfFormat,
    receipt_factory: object,
) -> None:
    renderer = FpdfReceiptRenderer()
    assert callable(receipt_factory)
    receipt = receipt_factory()
    assert isinstance(receipt, Receipt)

    pdf_bytes = renderer.generate(receipt, pdf_format=pdf_format)

    assert pdf_bytes.startswith(b"%PDF-")
    assert b"%%EOF" in pdf_bytes
    assert len(pdf_bytes) > 1_000


def test_fpdf_renderer_blocks_non_accepted_receipt() -> None:
    renderer = FpdfReceiptRenderer()
    factura = _accepted_factura()
    draft = Receipt(
        document_type=factura.document_type,
        series=factura.series,
        correlative=factura.correlative,
        issue_date=factura.issue_date,
        issue_time=factura.issue_time,
        company=factura.company,
        customer=factura.customer,
        totals=factura.totals,
        status=ReceiptStatus.PENDING_VERIFICATION,
        digest_value=factura.digest_value,
    )

    with pytest.raises(PdfGenerationNotAllowedError):
        renderer.generate(draft, pdf_format=PdfFormat.TICKET_80MM)
