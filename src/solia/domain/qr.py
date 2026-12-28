"""Pure-Python official SUNAT QR payload builder enforcing the No-CDR, No-PDF gate."""

from solia.domain.exceptions import PdfGenerationNotAllowedError
from solia.domain.models import Receipt
from solia.domain.state_machine import ensure_pdf_generation_allowed


def build_sunat_qr_payload(receipt: Receipt) -> str:
    """Build the official pipe-delimited SUNAT QR payload for an ACCEPTED receipt.

    Format:
        ``{ruc}|{doc_type}|{series}|{correlative}|{total_igv:.2f}|{payable_total:.2f}|{issue_date:%Y-%m-%d}|{customer_id_type}|{customer_id_number}|{digest_value}|``

    Raises:
        PdfGenerationNotAllowedError: If the receipt is not ``ACCEPTED`` or lacks a
            non-empty ``digest_value``.
    """
    ensure_pdf_generation_allowed(receipt.status)
    if not receipt.digest_value or not receipt.digest_value.strip():
        raise PdfGenerationNotAllowedError(
            "Receipt digest_value is required to generate the official SUNAT QR payload."
        )

    return (
        f"{receipt.company.ruc}|"
        f"{receipt.document_type.value}|"
        f"{receipt.series}|"
        f"{receipt.correlative}|"
        f"{receipt.totals.total_igv:.2f}|"
        f"{receipt.totals.payable_total:.2f}|"
        f"{receipt.issue_date:%Y-%m-%d}|"
        f"{receipt.customer.id_type.value}|"
        f"{receipt.customer.id_number}|"
        f"{receipt.digest_value.strip()}|"
    )
