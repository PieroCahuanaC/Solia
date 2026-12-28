"""Unit tests for the pure-Python official SUNAT QR payload builder."""

from datetime import date, time
from decimal import Decimal

import pytest

from solia.domain import (
    CompanyProfile,
    Customer,
    CustomerIdType,
    DocumentType,
    LineItemInput,
    PdfGenerationNotAllowedError,
    Receipt,
    ReceiptStatus,
    build_sunat_qr_payload,
    calculate_receipt_totals,
)


def _build_receipt(
    status: ReceiptStatus = ReceiptStatus.ACCEPTED,
    digest_value: str | None = "ABC123DIGEST==",
) -> Receipt:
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
                description="Silla ergonomica",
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
        issue_time=time(14, 30, 0),
        company=company,
        customer=customer,
        totals=totals,
        status=status,
        digest_value=digest_value,
    )


def test_build_sunat_qr_payload_matches_exact_official_pipe_format() -> None:
    receipt = _build_receipt()

    payload = build_sunat_qr_payload(receipt)

    assert payload == (
        "20000000001|01|F001|1|228.81|1500.00|2026-12-27|6|20601234567|ABC123DIGEST==|"
    )


@pytest.mark.parametrize(
    "blocked_status",
    [
        ReceiptStatus.DRAFT,
        ReceiptStatus.SIGNING,
        ReceiptStatus.SENDING,
        ReceiptStatus.REJECTED,
        ReceiptStatus.PENDING_VERIFICATION,
    ],
)
def test_build_sunat_qr_payload_blocks_non_accepted_receipts(
    blocked_status: ReceiptStatus,
) -> None:
    receipt = _build_receipt(status=blocked_status)
    with pytest.raises(PdfGenerationNotAllowedError, match="accepted SUNAT CDR"):
        build_sunat_qr_payload(receipt)


@pytest.mark.parametrize("bad_digest", [None, "", "   "])
def test_build_sunat_qr_payload_requires_non_empty_digest_value(
    bad_digest: str | None,
) -> None:
    receipt = _build_receipt(status=ReceiptStatus.ACCEPTED, digest_value=bad_digest)
    with pytest.raises(PdfGenerationNotAllowedError, match="digest_value"):
        build_sunat_qr_payload(receipt)
