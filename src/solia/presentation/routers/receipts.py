"""Electronic receipt issuance, history, voiding, reconciliation, and artifact routers."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Response, status

from solia.application.ports.pdf import PdfFormat
from solia.application.use_cases.persisted_billing import EmitLineItemRequest
from solia.domain.exceptions import ResourceNotFoundError
from solia.domain.models import Customer, DocumentType
from solia.domain.qr import build_sunat_qr_payload
from solia.domain.state_machine import ReceiptStatus, ensure_pdf_generation_allowed
from solia.infrastructure.security import build_whatsapp_share_url
from solia.presentation.auth import AuthenticatedUser, get_current_user
from solia.presentation.dependencies import AppContainer, get_container
from solia.presentation.schemas import (
    EmitReceiptRequest,
    EmitReceiptResponse,
    PriceWarningResponse,
    ReceiptResponse,
    ShareLinkRequest,
    ShareLinkResponse,
    VoidReceiptRequest,
)

router = APIRouter(prefix="/api/v1", tags=["Receipts"])


@router.post(
    "/companies/{company_id}/receipts",
    response_model=EmitReceiptResponse,
    status_code=status.HTTP_201_CREATED,
)
def emit_receipt(
    company_id: UUID,
    body: EmitReceiptRequest,
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> EmitReceiptResponse:
    """Emit a Factura (01) or Boleta (03) to SUNAT, upload XML/CDR, and persist."""
    customer = Customer(
        id_type=body.customer.id_type,
        id_number=body.customer.id_number,
        legal_name=body.customer.legal_name,
    )
    line_requests = [
        EmitLineItemRequest(
            description=item.description,
            quantity=item.quantity,
            unit_price=item.unit_price,
            igv_included=item.igv_included,
            unit_code=item.unit_code,
            product_id=item.product_id,
        )
        for item in body.items
    ]
    result = container.emit_uc.execute(
        company_id=company_id,
        document_type=body.document_type,
        series=body.series,
        customer=customer,
        items=line_requests,
        issue_date=body.issue_date,
        issue_time=body.issue_time,
    )
    return EmitReceiptResponse(
        receipt=ReceiptResponse.from_record(result.record, is_voided=False),
        warnings=[PriceWarningResponse.from_domain(w) for w in result.price_warnings],
    )


@router.get("/companies/{company_id}/receipts", response_model=list[ReceiptResponse])
def list_receipts(
    company_id: UUID,
    document_type: DocumentType | None = Query(default=None),
    receipt_status: ReceiptStatus | None = Query(default=None, alias="status"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> list[ReceiptResponse]:
    """List persisted receipt history for a company with optional filters."""
    company = container.company_repo.get_company_by_id(company_id)
    if company is None or not company.is_active:
        raise ResourceNotFoundError(f"Active company {company_id} not found.")

    records = container.receipt_repo.list_receipts(
        company_id=company_id,
        document_type=document_type,
        status=receipt_status,
        date_from=date_from,
        date_to=date_to,
    )
    return [
        ReceiptResponse.from_record(
            rec,
            is_voided=container.receipt_repo.has_accepted_credit_note(rec.id),
        )
        for rec in records
    ]


@router.get("/receipts/{receipt_id}", response_model=ReceiptResponse)
def get_receipt_detail(
    receipt_id: UUID,
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ReceiptResponse:
    """Fetch full detail for a persisted receipt including items and void status."""
    record = container.receipt_repo.get_receipt_by_id(receipt_id)
    if record is None:
        raise ResourceNotFoundError(f"Receipt {receipt_id} not found.")
    is_voided = container.receipt_repo.has_accepted_credit_note(record.id)
    return ReceiptResponse.from_record(record, is_voided=is_voided)


@router.post(
    "/receipts/{receipt_id}/void",
    response_model=ReceiptResponse,
    status_code=status.HTTP_201_CREATED,
)
def void_receipt(
    receipt_id: UUID,
    body: VoidReceiptRequest | None = Body(default=None),
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ReceiptResponse:
    """Issue a full-cancellation Credit Note (07) for an ACCEPTED Factura or Boleta."""
    req = body or VoidReceiptRequest()
    result = container.void_uc.execute(
        original_receipt_id=receipt_id,
        series=req.series,
        reason_description=req.reason_description,
        issue_date=req.issue_date,
        issue_time=req.issue_time,
    )
    return ReceiptResponse.from_record(result.record, is_voided=False)


@router.post("/receipts/{receipt_id}/reconcile", response_model=ReceiptResponse)
def reconcile_receipt(
    receipt_id: UUID,
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ReceiptResponse:
    """Reconcile a PENDING_VERIFICATION receipt via SUNAT getStatusCdr."""
    updated = container.reconcile_persisted_uc.execute(receipt_id)
    is_voided = container.receipt_repo.has_accepted_credit_note(updated.id)
    return ReceiptResponse.from_record(updated, is_voided=is_voided)


@router.get("/receipts/{receipt_id}/pdf")
def download_receipt_pdf(
    receipt_id: UUID,
    pdf_format: PdfFormat = Query(default=PdfFormat.A4, alias="format"),
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Response:
    """Stream receipt PDF (80mm or A4); strictly enforces the No-CDR, No-PDF gate."""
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


@router.get("/receipts/{receipt_id}/xml")
def download_receipt_xml(
    receipt_id: UUID,
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Response:
    """Download the signed UBL 2.1 XML artifact from private FileStoragePort."""
    record = container.receipt_repo.get_receipt_by_id(receipt_id)
    if record is None:
        raise ResourceNotFoundError(f"Receipt {receipt_id} not found.")
    if not record.xml_storage_path:
        raise ResourceNotFoundError(f"Signed XML artifact not available for receipt {receipt_id}.")

    xml_bytes = container.file_storage.read_bytes(record.xml_storage_path)
    filename = f"{record.receipt.sunat_filename}.xml"
    return Response(
        content=xml_bytes,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/receipts/{receipt_id}/cdr")
def download_receipt_cdr(
    receipt_id: UUID,
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> Response:
    """Download the SUNAT ApplicationResponse CDR XML artifact (404 if absent)."""
    record = container.receipt_repo.get_receipt_by_id(receipt_id)
    if record is None:
        raise ResourceNotFoundError(f"Receipt {receipt_id} not found.")
    if not record.cdr_storage_path:
        raise ResourceNotFoundError(f"SUNAT CDR artifact not available for receipt {receipt_id}.")

    cdr_bytes = container.file_storage.read_bytes(record.cdr_storage_path)
    filename = f"R-{record.receipt.sunat_filename}.xml"
    return Response(
        content=cdr_bytes,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/receipts/{receipt_id}/share-link", response_model=ShareLinkResponse)
def create_share_link(
    receipt_id: UUID,
    body: ShareLinkRequest | None = Body(default=None),
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ShareLinkResponse:
    """Generate a temporary signed PDF URL and optional 1-tap Peruvian wa.me deep link."""
    req = body or ShareLinkRequest()
    record = container.receipt_repo.get_receipt_by_id(receipt_id)
    if record is None:
        raise ResourceNotFoundError(f"Receipt {receipt_id} not found.")

    # Enforce No-CDR, No-PDF + digest presence before issuing a public share link.
    build_sunat_qr_payload(record.receipt)

    ttl_seconds = container.settings.share_link_ttl_seconds
    token = container.share_token_service.create_token(
        receipt_id=record.id,
        pdf_format=req.format,
        ttl_seconds=ttl_seconds,
    )
    base_url = container.settings.public_base_url.rstrip("/")
    pdf_url = f"{base_url}/api/v1/public/receipts/{token}/pdf"
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl_seconds)

    wa_me_url: str | None = None
    if req.whatsapp_phone is not None and req.whatsapp_phone.strip():
        wa_me_url = build_whatsapp_share_url(
            phone=req.whatsapp_phone,
            document_number=record.receipt.document_number,
            share_url=pdf_url,
        )

    return ShareLinkResponse(
        pdf_url=pdf_url,
        expires_at=expires_at,
        wa_me_url=wa_me_url,
    )
