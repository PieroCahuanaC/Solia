"""Pure-Python billing domain layer (zero third-party dependencies)."""

from solia.domain.amount_words import amount_to_spanish_words
from solia.domain.exceptions import (
    DomainError,
    DomainValidationError,
    InvalidStateTransitionError,
    PdfGenerationNotAllowedError,
)
from solia.domain.models import (
    BOLETA_DNI_THRESHOLD,
    DEFAULT_CANCELLATION_REASON,
    CalculatedLineItem,
    CompanyProfile,
    CreditNoteReasonCode,
    Customer,
    CustomerIdType,
    DocumentType,
    LineItemInput,
    Receipt,
    ReceiptTotals,
    create_cancellation_credit_note,
)
from solia.domain.state_machine import (
    ALLOWED_TRANSITIONS,
    ReceiptStatus,
    can_generate_pdf,
    ensure_pdf_generation_allowed,
    transition_status,
)
from solia.domain.tax_engine import DEFAULT_IGV_RATE, calculate_receipt_totals

__all__ = [
    "ALLOWED_TRANSITIONS",
    "BOLETA_DNI_THRESHOLD",
    "DEFAULT_CANCELLATION_REASON",
    "DEFAULT_IGV_RATE",
    "CalculatedLineItem",
    "CompanyProfile",
    "CreditNoteReasonCode",
    "Customer",
    "CustomerIdType",
    "DocumentType",
    "DomainError",
    "DomainValidationError",
    "InvalidStateTransitionError",
    "LineItemInput",
    "PdfGenerationNotAllowedError",
    "Receipt",
    "ReceiptStatus",
    "ReceiptTotals",
    "amount_to_spanish_words",
    "calculate_receipt_totals",
    "can_generate_pdf",
    "create_cancellation_credit_note",
    "ensure_pdf_generation_allowed",
    "transition_status",
]
