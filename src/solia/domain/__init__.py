"""Pure-Python billing domain layer (zero third-party dependencies)."""

from solia.domain.exceptions import DomainError, DomainValidationError
from solia.domain.models import CalculatedLineItem, LineItemInput, ReceiptTotals
from solia.domain.tax_engine import DEFAULT_IGV_RATE, calculate_receipt_totals

__all__ = [
    "DEFAULT_IGV_RATE",
    "CalculatedLineItem",
    "DomainError",
    "DomainValidationError",
    "LineItemInput",
    "ReceiptTotals",
    "calculate_receipt_totals",
]
