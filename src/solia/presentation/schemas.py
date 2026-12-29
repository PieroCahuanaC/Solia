"""Pydantic v2 request and response schemas for the Solia REST API (strictly Decimal)."""

from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from solia.application.ports.pdf import PdfFormat
from solia.application.ports.persistence import (
    CompanyRecord,
    PersistedReceiptRecord,
    SeriesRecord,
)
from solia.domain.catalog import PriceWarning, Product
from solia.domain.drafting import (
    DraftedCustomer,
    DraftedLineItem,
    ReceiptDraftPreview,
)
from solia.domain.models import (
    DEFAULT_CANCELLATION_REASON,
    CustomerIdType,
    DocumentType,
)
from solia.domain.state_machine import ReceiptStatus


class HealthResponse(BaseModel):
    """Unauthenticated service health response."""

    status: str
    service: str


class ErrorResponse(BaseModel):
    """Consistent structured error envelope."""

    code: str
    detail: str


# --- Companies & Series ---


class RegisterCompanyRequest(BaseModel):
    """Request payload to register a multi-RUC taxpayer tenant."""

    ruc: str = Field(..., min_length=11, max_length=11)
    legal_name: str = Field(..., min_length=1, max_length=200)
    trade_name: str = Field(..., min_length=1, max_length=200)
    ubigeo: str = Field(..., min_length=6, max_length=6)
    address: str = Field(..., min_length=1, max_length=300)
    department: str = Field(..., min_length=1, max_length=100)
    province: str = Field(..., min_length=1, max_length=100)
    district: str = Field(..., min_length=1, max_length=100)
    address_type_code: str = Field(default="0000", min_length=4, max_length=4)
    sunat_env: str = Field(default="beta")
    sol_user: str = Field(..., min_length=1, max_length=64)
    sol_password: str = Field(..., min_length=1)
    pfx_base64: str = Field(..., min_length=1)
    pfx_password: str = Field(default="")
    catalog_company_id: UUID | None = None


class SeriesResponse(BaseModel):
    """Document series state and current correlative counter."""

    id: UUID
    company_id: UUID
    document_type: DocumentType
    series: str
    current_correlative: int
    is_active: bool

    @classmethod
    def from_record(cls, record: SeriesRecord) -> "SeriesResponse":
        return cls(
            id=record.id,
            company_id=record.company_id,
            document_type=record.document_type,
            series=record.series,
            current_correlative=record.current_correlative,
            is_active=record.is_active,
        )


class CompanyResponse(BaseModel):
    """Sanitized tenant profile — NEVER exposes .pfx bytes, pfx_password, or sol_password."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    ruc: str
    legal_name: str
    trade_name: str
    ubigeo: str
    address: str
    department: str
    province: str
    district: str
    address_type_code: str
    sunat_env: str
    sol_user: str
    is_active: bool
    catalog_company_id: UUID | None = None

    @classmethod
    def from_record(cls, record: CompanyRecord) -> "CompanyResponse":
        return cls(
            id=record.id,
            ruc=record.profile.ruc,
            legal_name=record.profile.legal_name,
            trade_name=record.profile.trade_name,
            ubigeo=record.profile.ubigeo,
            address=record.profile.address,
            department=record.profile.department,
            province=record.profile.province,
            district=record.profile.district,
            address_type_code=record.profile.address_type_code,
            sunat_env=record.sunat_env,
            sol_user=record.sol_user,
            is_active=record.is_active,
            catalog_company_id=record.catalog_company_id,
        )


class RegisterCompanyResponse(BaseModel):
    """Sanitized response after registering a company and its default series."""

    company: CompanyResponse
    series: list[SeriesResponse]


# --- Product Catalog ---


class CreateProductRequest(BaseModel):
    """Request payload to register a canonical per-RUC catalog item."""

    canonical_name: str = Field(..., min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=100)
    suggested_price: Decimal = Field(..., gt=Decimal("0"))
    min_price: Decimal | None = Field(default=None, gt=Decimal("0"))


class UpdateProductRequest(BaseModel):
    """Partial update payload for a canonical per-RUC catalog item."""

    canonical_name: str | None = Field(default=None, min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=100)
    suggested_price: Decimal | None = Field(default=None, gt=Decimal("0"))
    min_price: Decimal | None = Field(default=None, gt=Decimal("0"))
    clear_min_price: bool = False
    is_active: bool | None = None


class ProductResponse(BaseModel):
    """Canonical per-RUC catalog item."""

    id: UUID
    company_id: UUID
    canonical_name: str
    category: str | None
    suggested_price: Decimal
    min_price: Decimal | None
    is_active: bool

    @classmethod
    def from_domain(cls, product: Product) -> "ProductResponse":
        return cls(
            id=product.id,
            company_id=product.company_id,
            canonical_name=product.canonical_name,
            category=product.category,
            suggested_price=product.suggested_price,
            min_price=product.min_price,
            is_active=product.is_active,
        )


class PriceWarningResponse(BaseModel):
    """Non-blocking soft warning emitted when a sale price is below min_price."""

    product_id: UUID
    canonical_name: str
    min_price: Decimal
    offered_price: Decimal
    message: str

    @classmethod
    def from_domain(cls, warning: PriceWarning) -> "PriceWarningResponse":
        return cls(
            product_id=warning.product_id,
            canonical_name=warning.canonical_name,
            min_price=warning.min_price,
            offered_price=warning.offered_price,
            message=warning.message,
        )


# --- Receipts & Documents ---


class CustomerSchema(BaseModel):
    """Buyer identification and legal name."""

    id_type: CustomerIdType
    id_number: str = Field(..., min_length=1, max_length=15)
    legal_name: str = Field(..., min_length=1, max_length=200)


class EmitLineItemSchema(BaseModel):
    """Single line item in an emission request (Decimal strictly, tax-inclusive by default)."""

    description: str = Field(..., min_length=1, max_length=300)
    quantity: Decimal = Field(..., gt=Decimal("0"))
    unit_price: Decimal = Field(..., gt=Decimal("0"))
    igv_included: bool = True
    unit_code: str = Field(default="NIU", min_length=1, max_length=10)
    product_id: UUID | None = None


class EmitReceiptRequest(BaseModel):
    """Request payload to issue a Factura (01) or Boleta (03) to SUNAT."""

    document_type: DocumentType
    series: str = Field(..., min_length=4, max_length=4)
    customer: CustomerSchema
    items: list[EmitLineItemSchema] = Field(..., min_length=1)
    issue_date: date | None = None
    issue_time: time | None = None


class VoidReceiptRequest(BaseModel):
    """Optional overrides when voiding an ACCEPTED receipt via Credit Note (07)."""

    series: str | None = Field(default=None, min_length=4, max_length=4)
    reason_description: str = Field(
        default=DEFAULT_CANCELLATION_REASON,
        min_length=1,
        max_length=250,
    )
    issue_date: date | None = None
    issue_time: time | None = None


class ReceiptItemResponse(BaseModel):
    """Calculated line-item snapshot persisted on an electronic receipt."""

    description: str
    unit_code: str
    quantity: Decimal
    unit_value_excl_igv: Decimal
    unit_price_incl_igv: Decimal
    line_extension_amount: Decimal
    igv_amount: Decimal
    line_total_amount: Decimal
    product_id: UUID | None = None


class ReceiptResponse(BaseModel):
    """Persisted electronic receipt summary and detail response."""

    id: UUID
    company_id: UUID
    reference_receipt_id: UUID | None
    document_type: DocumentType
    series: str
    correlative: int
    document_number: str
    sunat_filename: str
    issue_date: date
    issue_time: time
    customer: CustomerSchema
    currency: str
    igv_rate: Decimal
    op_gravada: Decimal
    total_igv: Decimal
    payable_total: Decimal
    status: ReceiptStatus
    digest_value: str | None
    sunat_code: str | None
    sunat_description: str | None
    sunat_notes: list[str]
    reference_document_number: str | None
    credit_note_reason_code: str | None
    credit_note_reason_description: str | None
    pdf_available: bool
    is_voided: bool = False
    created_at: datetime
    items: list[ReceiptItemResponse]

    @classmethod
    def from_record(
        cls,
        record: PersistedReceiptRecord,
        *,
        is_voided: bool = False,
    ) -> "ReceiptResponse":
        receipt = record.receipt
        items: list[ReceiptItemResponse] = []
        for idx, item in enumerate(receipt.totals.items):
            prod_id = record.item_product_ids[idx] if idx < len(record.item_product_ids) else None
            items.append(
                ReceiptItemResponse(
                    description=item.description,
                    unit_code=item.unit_code,
                    quantity=item.quantity,
                    unit_value_excl_igv=item.unit_value_excl_igv,
                    unit_price_incl_igv=item.unit_price_incl_igv,
                    line_extension_amount=item.line_extension_amount,
                    igv_amount=item.igv_amount,
                    line_total_amount=item.line_total_amount,
                    product_id=prod_id,
                )
            )

        return cls(
            id=record.id,
            company_id=record.company_id,
            reference_receipt_id=record.reference_receipt_id,
            document_type=receipt.document_type,
            series=receipt.series,
            correlative=receipt.correlative,
            document_number=receipt.document_number,
            sunat_filename=receipt.sunat_filename,
            issue_date=receipt.issue_date,
            issue_time=receipt.issue_time,
            customer=CustomerSchema(
                id_type=receipt.customer.id_type,
                id_number=receipt.customer.id_number,
                legal_name=receipt.customer.legal_name,
            ),
            currency=receipt.totals.currency,
            igv_rate=receipt.totals.igv_rate,
            op_gravada=receipt.totals.op_gravada,
            total_igv=receipt.totals.total_igv,
            payable_total=receipt.totals.payable_total,
            status=receipt.status,
            digest_value=receipt.digest_value,
            sunat_code=receipt.sunat_code,
            sunat_description=receipt.sunat_description,
            sunat_notes=list(receipt.sunat_notes),
            reference_document_number=receipt.reference_document_number,
            credit_note_reason_code=(
                receipt.credit_note_reason_code.value
                if receipt.credit_note_reason_code is not None
                else None
            ),
            credit_note_reason_description=receipt.credit_note_reason_description,
            pdf_available=receipt.status == ReceiptStatus.ACCEPTED,
            is_voided=is_voided,
            created_at=record.created_at,
            items=items,
        )


class EmitReceiptResponse(BaseModel):
    """Response returned after emitting a receipt, including soft price warnings."""

    receipt: ReceiptResponse
    warnings: list[PriceWarningResponse] = Field(default_factory=list)


class ShareLinkRequest(BaseModel):
    """Request payload to generate a temporary signed PDF share URL and optional wa.me link."""

    format: PdfFormat = PdfFormat.A4
    whatsapp_phone: str | None = None


class ShareLinkResponse(BaseModel):
    """Temporary signed PDF share link and optional 1-tap WhatsApp deep link."""

    pdf_url: str
    expires_at: datetime
    wa_me_url: str | None = None


# --- HITL AI Drafting & Identity Lookup ---


class DraftFromTextRequest(BaseModel):
    """Free-text Peruvian Spanish prompt submitted by a seller for HITL receipt drafting."""

    text: str = Field(..., min_length=1, max_length=2000)


class DraftedCustomerResponse(BaseModel):
    """Resolved customer block for a draft preview."""

    id_type: CustomerIdType
    id_number: str
    legal_name: str
    lookup_source: str

    @classmethod
    def from_domain(cls, customer: DraftedCustomer) -> "DraftedCustomerResponse":
        return cls(
            id_type=customer.id_type,
            id_number=customer.id_number,
            legal_name=customer.legal_name,
            lookup_source=customer.lookup_source,
        )


class DraftedLineItemResponse(BaseModel):
    """Extracted line item with catalog match and new-product suggestion metadata."""

    description: str
    quantity: Decimal
    unit_price: Decimal
    igv_included: bool
    matched_product_id: UUID | None = None
    suggested_new_product: bool = False
    suggested_category: str | None = None

    @classmethod
    def from_domain(cls, item: DraftedLineItem) -> "DraftedLineItemResponse":
        return cls(
            description=item.description,
            quantity=item.quantity,
            unit_price=item.unit_price,
            igv_included=item.igv_included,
            matched_product_id=item.matched_product_id,
            suggested_new_product=item.suggested_new_product,
            suggested_category=item.suggested_category,
        )


class DraftTotalsResponse(BaseModel):
    """Deterministically computed PEN totals for an editable draft preview."""

    currency: str
    igv_rate: Decimal
    op_gravada: Decimal
    total_igv: Decimal
    payable_total: Decimal
    items: list[ReceiptItemResponse]


class DraftReceiptResponse(BaseModel):
    """Editable HITL draft preview returned by POST /draft-from-text."""

    document_type: DocumentType
    suggested_series: str
    customer: DraftedCustomerResponse
    items: list[DraftedLineItemResponse]
    totals: DraftTotalsResponse | None
    price_warnings: list[PriceWarningResponse]
    missing_fields: list[str]
    needs_clarification: bool
    clarification_question: str | None
    whatsapp_phone: str | None
    ready_to_emit: bool

    @classmethod
    def from_domain(cls, preview: ReceiptDraftPreview) -> "DraftReceiptResponse":
        totals_resp: DraftTotalsResponse | None = None
        if preview.totals is not None:
            calc_items = [
                ReceiptItemResponse(
                    description=line.description,
                    unit_code=line.unit_code,
                    quantity=line.quantity,
                    unit_value_excl_igv=line.unit_value_excl_igv,
                    unit_price_incl_igv=line.unit_price_incl_igv,
                    line_extension_amount=line.line_extension_amount,
                    igv_amount=line.igv_amount,
                    line_total_amount=line.line_total_amount,
                    product_id=(
                        preview.items[idx].matched_product_id
                        if idx < len(preview.items)
                        else None
                    ),
                )
                for idx, line in enumerate(preview.totals.items)
            ]
            totals_resp = DraftTotalsResponse(
                currency=preview.totals.currency,
                igv_rate=preview.totals.igv_rate,
                op_gravada=preview.totals.op_gravada,
                total_igv=preview.totals.total_igv,
                payable_total=preview.totals.payable_total,
                items=calc_items,
            )

        return cls(
            document_type=preview.document_type,
            suggested_series=preview.suggested_series,
            customer=DraftedCustomerResponse.from_domain(preview.customer),
            items=[DraftedLineItemResponse.from_domain(i) for i in preview.items],
            totals=totals_resp,
            price_warnings=[
                PriceWarningResponse.from_domain(w) for w in preview.price_warnings
            ],
            missing_fields=list(preview.missing_fields),
            needs_clarification=preview.needs_clarification,
            clarification_question=preview.clarification_question,
            whatsapp_phone=preview.whatsapp_phone,
            ready_to_emit=preview.ready_to_emit,
        )


class IdentityLookupResponse(BaseModel):
    """Peruvian DNI/RUC lookup result with graceful manual fallback flag."""

    found: bool
    id_type: CustomerIdType
    id_number: str
    legal_name: str | None = None
    address: str | None = None
    source: str | None = None
