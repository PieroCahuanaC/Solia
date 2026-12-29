"""Pure-Python billing domain layer (zero third-party dependencies)."""

from solia.domain.amount_words import amount_to_spanish_words
from solia.domain.catalog import PriceWarning, Product, evaluate_sale_price
from solia.domain.clock import PERU_TIMEZONE, peru_current_time, peru_now, peru_today
from solia.domain.drafting import (
    AiExtractedIntent,
    DraftedCustomer,
    DraftedLineItem,
    ReceiptDraftPreview,
    build_draft_preview,
)
from solia.domain.exceptions import (
    DomainError,
    DomainValidationError,
    DuplicateResourceError,
    InvalidShareTokenError,
    InvalidStateTransitionError,
    PdfGenerationNotAllowedError,
    ReceiptAlreadyVoidedError,
    ResourceNotFoundError,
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
from solia.domain.qr import build_sunat_qr_payload
from solia.domain.state_machine import (
    ALLOWED_TRANSITIONS,
    ReceiptStatus,
    can_generate_pdf,
    ensure_pdf_generation_allowed,
    transition_status,
)
from solia.domain.tax_engine import DEFAULT_IGV_RATE, calculate_receipt_totals
from solia.domain.text import (
    fold_diacritics,
    matches_diacritic_insensitive,
    normalize_upper,
)

__all__ = [
    "ALLOWED_TRANSITIONS",
    "BOLETA_DNI_THRESHOLD",
    "DEFAULT_CANCELLATION_REASON",
    "DEFAULT_IGV_RATE",
    "PERU_TIMEZONE",
    "AiExtractedIntent",
    "CalculatedLineItem",
    "CompanyProfile",
    "CreditNoteReasonCode",
    "Customer",
    "CustomerIdType",
    "DocumentType",
    "DomainError",
    "DomainValidationError",
    "DraftedCustomer",
    "DraftedLineItem",
    "DuplicateResourceError",
    "InvalidShareTokenError",
    "InvalidStateTransitionError",
    "LineItemInput",
    "PdfGenerationNotAllowedError",
    "PriceWarning",
    "Product",
    "Receipt",
    "ReceiptAlreadyVoidedError",
    "ReceiptDraftPreview",
    "ReceiptStatus",
    "ReceiptTotals",
    "ResourceNotFoundError",
    "amount_to_spanish_words",
    "build_draft_preview",
    "build_sunat_qr_payload",
    "calculate_receipt_totals",
    "can_generate_pdf",
    "create_cancellation_credit_note",
    "ensure_pdf_generation_allowed",
    "evaluate_sale_price",
    "fold_diacritics",
    "matches_diacritic_insensitive",
    "normalize_upper",
    "peru_current_time",
    "peru_now",
    "peru_today",
    "transition_status",
]
