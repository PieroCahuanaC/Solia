"""Unauthenticated token-verified public PDF sharing endpoint."""

from fastapi import APIRouter, Depends, Response

from solia.domain.exceptions import ResourceNotFoundError
from solia.domain.state_machine import ensure_pdf_generation_allowed
from solia.presentation.dependencies import AppContainer, get_container
from solia.presentation.rate_limit import enforce_public_pdf_rate_limit

router = APIRouter(prefix="/api/v1/public", tags=["Public Share"])


@router.get("/receipts/{token}/pdf")
def download_public_shared_pdf(
    token: str,
    _rate_limit: None = Depends(enforce_public_pdf_rate_limit),
    container: AppContainer = Depends(get_container),
) -> Response:
    """Verify signed HMAC share token, enforce No-CDR No-PDF, and stream receipt PDF."""
    receipt_id, pdf_format = container.share_token_service.verify_token(token)
    record = container.receipt_repo.get_receipt_by_id(receipt_id)
    if record is None:
        raise ResourceNotFoundError(f"Receipt {receipt_id} not found.")

    ensure_pdf_generation_allowed(record.receipt.status)
    pdf_bytes = container.pdf_generator.generate(record.receipt, pdf_format=pdf_format)
    filename = record.receipt.pdf_filename
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
