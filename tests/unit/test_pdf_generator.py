"""Unit tests for pure-Python FpdfReceiptRenderer (Emprender SUNAT A4 default & 80mm)."""

import re
import zlib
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
from solia.infrastructure.pdf.fpdf_renderer import _normalize_pdf_text


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    """Decompress FlateDecode PDF streams to inspect rendered text directly."""
    chunks: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.DOTALL):
        raw = match.group(1)
        try:
            decoded = zlib.decompress(raw).decode("latin-1", errors="ignore")
            chunks.append(decoded)
        except zlib.error:
            continue
    return "\n".join(chunks)


def _company() -> CompanyProfile:
    return CompanyProfile(
        ruc="20000000001",
        legal_name="MUEBLERÍA SOLÍA PERÚ S.A.C.",
        trade_name="MUEBLERÍA PIERO — HYCA SAC",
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
                description="ESCRITORIO DE MELAMINA — EDICIÓN EJECUTIVA",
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
                description="CÓMODA DE MELAMINA 1.20M CON ESPEJO",
                quantity=Decimal("1"),
                unit_price=Decimal("360.00"),
                igv_included=True,
            ),
            LineItemInput(
                description="SILLA DE METAL",
                quantity=Decimal("2"),
                unit_price=Decimal("55.00"),
                igv_included=True,
            ),
        ]
    )
    return Receipt(
        document_type=DocumentType.BOLETA,
        series="B001",
        correlative=1,
        issue_date=date(2026, 12, 27),
        issue_time=time(11, 20, 0),
        company=_company(),
        customer=Customer(
            id_type=CustomerIdType.DNI,
            id_number="45678912",
            legal_name="JUAN PÉREZ GARCÍA",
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


def test_normalize_pdf_text_replaces_unicode_punctuation_and_preserves_spanish_accents() -> None:
    raw = "MUEBLERÍA PIERO \u2014 \u201cCÓMODA\u201d \u2018ÑANDÚ\u2019\u2026"
    normalized = _normalize_pdf_text(raw)

    assert "?" not in normalized
    assert normalized == "MUEBLERÍA PIERO - \"CÓMODA\" 'ÑANDÚ'..."


def test_default_format_is_emprender_sunat_a4_with_zero_question_marks() -> None:
    renderer = FpdfReceiptRenderer()
    factura = _accepted_factura()

    default_bytes = renderer.generate(factura)
    text = _extract_pdf_text(default_bytes)

    assert default_bytes.startswith(b"%PDF-")
    assert "27/12/2026" in text
    assert "Valor Unitario" in text
    assert "Op. Gravada" in text
    assert "1,500.00" in text
    assert "1,271.19" in text
    assert "SON: MIL QUINIENTOS CON 00/100 SOLES" in text
    assert "MUEBLER" in text
    assert "PIERO - HYCA SAC" in text
    assert "PIERO ? HYCA SAC" not in text


@pytest.mark.parametrize("pdf_format", [PdfFormat.A4, PdfFormat.TICKET_80MM])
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
        renderer.generate(draft)


@pytest.mark.parametrize("pdf_format", [PdfFormat.A4, PdfFormat.TICKET_80MM])
def test_anonymous_boleta_renders_dash_for_customer_document(pdf_format: PdfFormat) -> None:
    renderer = FpdfReceiptRenderer()
    totals = calculate_receipt_totals(
        [
            LineItemInput(
                description="SILLA DE METAL",
                quantity=Decimal("1"),
                unit_price=Decimal("55.00"),
                igv_included=True,
            )
        ]
    )
    anonymous_boleta = Receipt(
        document_type=DocumentType.BOLETA,
        series="B001",
        correlative=2,
        issue_date=date(2026, 12, 27),
        issue_time=time(15, 45, 0),
        company=_company(),
        customer=Customer(
            id_type=CustomerIdType.NONE,
            id_number="-",
            legal_name="CLIENTE VARIOS",
        ),
        totals=totals,
        status=ReceiptStatus.ACCEPTED,
        digest_value="ANON-DIGEST-VALUE==",
    )

    pdf_bytes = renderer.generate(anonymous_boleta, pdf_format=pdf_format)
    text = _extract_pdf_text(pdf_bytes)

    assert pdf_bytes.startswith(b"%PDF-")
    assert "CLIENTE VARIOS" in text
    assert "Doc. Identidad" in text
    assert "(-)" in text or "Doc. Identidad: -" in text or ": -" in text
