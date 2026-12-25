"""Pure-Python billing domain layer (zero third-party dependencies)."""

from solia.domain.amount_words import amount_to_spanish_words
from solia.domain.exceptions import (
    DomainError,
    DomainValidationError,
    InvalidStateTransitionError,
    PdfGenerationNotAllowedError,
)
from solia.domain.models import (
    CalculatedLineItem,
    CompanyProfile,
    Customer,
    CustomerIdType,
    DocumentType,
    LineItemInput,
    Receipt,
    ReceiptTotals,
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
    "DEFAULT_IGV_RATE",
    "CalculatedLineItem",
    "CompanyProfile",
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
    "ensure_pdf_generation_allowed",
    "transition_status",
]
