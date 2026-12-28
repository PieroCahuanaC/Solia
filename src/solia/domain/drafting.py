"""Pure-Python HITL AI receipt drafting models and deterministic readiness rules."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from solia.domain.catalog import PriceWarning
from solia.domain.exceptions import DomainValidationError
from solia.domain.models import (
    BOLETA_DNI_THRESHOLD,
    CustomerIdType,
    DocumentType,
    LineItemInput,
    ReceiptTotals,
)
from solia.domain.tax_engine import calculate_receipt_totals


def _require_positive_decimal(value: object, field_name: str) -> Decimal:
    """Validate strictly positive finite Decimal (never float)."""
    if isinstance(value, float):
        raise DomainValidationError(
            f"{field_name} must be a Decimal, not float; floating-point arithmetic is forbidden."
        )
    if not isinstance(value, Decimal):
        raise DomainValidationError(f"{field_name} must be a Decimal.")
    if not value.is_finite():
        raise DomainValidationError(f"{field_name} must be a finite Decimal.")
    if value <= Decimal("0"):
        raise DomainValidationError(f"{field_name} must be strictly greater than zero.")
    return value


def _is_digits(value: str | None, length: int) -> bool:
    return (
        isinstance(value, str)
        and len(value) == length
        and value.isascii()
        and value.isdigit()
    )


@dataclass(frozen=True)
class DraftedLineItem:
    """Structured line item extracted by AI prior to human confirmation."""

    description: str
    quantity: Decimal
    unit_price: Decimal
    igv_included: bool = True
    matched_product_id: UUID | None = None
    suggested_new_product: bool = False
    suggested_category: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.description, str) or not self.description.strip():
            raise DomainValidationError("description must be a non-empty string.")
        _require_positive_decimal(self.quantity, "quantity")
        _require_positive_decimal(self.unit_price, "unit_price")


@dataclass(frozen=True)
class AiExtractedIntent:
    """Structured intent returned by an LLM (zero computed monetary totals)."""

    document_type: DocumentType
    customer_id_type: CustomerIdType | None = None
    customer_id_number: str | None = None
    customer_name: str | None = None
    items: tuple[DraftedLineItem, ...] = ()
    whatsapp_phone: str | None = None
    needs_clarification: bool = False
    clarification_question: str | None = None
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.document_type not in {DocumentType.FACTURA, DocumentType.BOLETA}:
            raise DomainValidationError(
                "AI drafting only supports FACTURA (01) and BOLETA (03) documents."
            )


@dataclass(frozen=True)
class DraftedCustomer:
    """Resolved customer block for a human-in-the-loop receipt draft preview."""

    id_type: CustomerIdType
    id_number: str
    legal_name: str
    lookup_source: str  # local_cache | external_api | user_input | anonymous | manual_required


@dataclass(frozen=True)
class ReceiptDraftPreview:
    """Complete deterministic HITL draft preview ready for human review and confirmation."""

    document_type: DocumentType
    suggested_series: str
    customer: DraftedCustomer
    items: tuple[DraftedLineItem, ...]
    totals: ReceiptTotals | None
    price_warnings: tuple[PriceWarning, ...]
    missing_fields: tuple[str, ...]
    needs_clarification: bool
    clarification_question: str | None
    whatsapp_phone: str | None
    ready_to_emit: bool


def _resolve_draft_customer(
    intent: AiExtractedIntent,
    totals: ReceiptTotals | None,
    resolved_customer: DraftedCustomer | None,
    missing_fields: list[str],
) -> DraftedCustomer:
    """Apply SUNAT Factura RUC and Boleta >= 700 PEN customer readiness rules."""
    if resolved_customer is not None:
        id_type: CustomerIdType | None = resolved_customer.id_type
        id_number = resolved_customer.id_number.strip()
        legal_name = resolved_customer.legal_name.strip()
        source = resolved_customer.lookup_source
    else:
        id_type = intent.customer_id_type
        id_number = (intent.customer_id_number or "").strip()
        legal_name = (intent.customer_name or "").strip()
        source = "user_input" if (id_number or legal_name) else "manual_required"

    if intent.document_type == DocumentType.FACTURA:
        has_valid_ruc = id_type == CustomerIdType.RUC and _is_digits(id_number, 11)
        if not has_valid_ruc:
            missing_fields.append("customer_ruc")
            source = "manual_required"
        if not legal_name:
            missing_fields.append("customer_legal_name")
            source = "manual_required"
        return DraftedCustomer(
            id_type=CustomerIdType.RUC,
            id_number=id_number,
            legal_name=legal_name,
            lookup_source=source,
        )

    # DocumentType.BOLETA (03)
    has_valid_dni = id_type == CustomerIdType.DNI and _is_digits(id_number, 8)
    has_valid_ruc = id_type == CustomerIdType.RUC and _is_digits(id_number, 11)
    requires_identification = totals is not None and totals.payable_total >= BOLETA_DNI_THRESHOLD

    if requires_identification:
        if not (has_valid_dni or has_valid_ruc):
            missing_fields.append("customer_dni")
            source = "manual_required"
        if not legal_name:
            missing_fields.append("customer_legal_name")
            source = "manual_required"
        effective_type = id_type if id_type in {CustomerIdType.DNI, CustomerIdType.RUC} else (
            CustomerIdType.DNI
        )
        return DraftedCustomer(
            id_type=effective_type,
            id_number=id_number,
            legal_name=legal_name,
            lookup_source=source,
        )

    # Boleta < 700.00 PEN (or totals absent): anonymous consumer allowed when no ID provided
    if has_valid_dni or has_valid_ruc:
        assert id_type is not None
        if not legal_name:
            missing_fields.append("customer_legal_name")
            source = "manual_required"
        return DraftedCustomer(
            id_type=id_type,
            id_number=id_number,
            legal_name=legal_name,
            lookup_source=source,
        )

    return DraftedCustomer(
        id_type=CustomerIdType.NONE,
        id_number="-",
        legal_name="CLIENTE VARIOS",
        lookup_source="anonymous",
    )


def build_draft_preview(
    intent: AiExtractedIntent,
    suggested_series: str,
    resolved_customer: DraftedCustomer | None = None,
    price_warnings: Sequence[PriceWarning] = (),
) -> ReceiptDraftPreview:
    """Deterministically calculate totals and SUNAT readiness flags for an AI draft."""
    missing_fields: list[str] = []

    totals: ReceiptTotals | None = None
    if intent.items:
        line_inputs = [
            LineItemInput(
                description=item.description,
                quantity=item.quantity,
                unit_price=item.unit_price,
                igv_included=item.igv_included,
            )
            for item in intent.items
        ]
        totals = calculate_receipt_totals(line_inputs)
    else:
        missing_fields.append("items")

    customer = _resolve_draft_customer(
        intent=intent,
        totals=totals,
        resolved_customer=resolved_customer,
        missing_fields=missing_fields,
    )

    ready_to_emit = (
        not missing_fields and not intent.needs_clarification and totals is not None
    )

    return ReceiptDraftPreview(
        document_type=intent.document_type,
        suggested_series=suggested_series,
        customer=customer,
        items=intent.items,
        totals=totals,
        price_warnings=tuple(price_warnings),
        missing_fields=tuple(missing_fields),
        needs_clarification=intent.needs_clarification,
        clarification_question=intent.clarification_question,
        whatsapp_phone=intent.whatsapp_phone,
        ready_to_emit=ready_to_emit,
    )
