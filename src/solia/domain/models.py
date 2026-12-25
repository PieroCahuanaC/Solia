"""Immutable domain value objects for deterministic tax calculation."""

from dataclasses import dataclass
from decimal import Decimal

from solia.domain.exceptions import DomainValidationError


def _require_decimal(value: object, field_name: str) -> Decimal:
    """Validate that a numeric domain input is a finite Decimal and never a float."""
    if isinstance(value, float):
        raise DomainValidationError(
            f"{field_name} must be a Decimal, not float; floating-point arithmetic is forbidden."
        )
    if not isinstance(value, Decimal):
        raise DomainValidationError(f"{field_name} must be a Decimal.")
    if not value.is_finite():
        raise DomainValidationError(f"{field_name} must be a finite Decimal.")
    return value


@dataclass(frozen=True)
class LineItemInput:
    """Input representation of a single taxable receipt line item."""

    description: str
    quantity: Decimal
    unit_price: Decimal
    igv_included: bool = True
    unit_code: str = "NIU"

    def __post_init__(self) -> None:
        if not isinstance(self.description, str) or not self.description.strip():
            raise DomainValidationError("description must be a non-empty string.")
        if not isinstance(self.unit_code, str) or not self.unit_code.strip():
            raise DomainValidationError("unit_code must be a non-empty string.")

        quantity = _require_decimal(self.quantity, "quantity")
        unit_price = _require_decimal(self.unit_price, "unit_price")

        if quantity <= Decimal("0"):
            raise DomainValidationError("quantity must be strictly greater than zero.")
        if unit_price <= Decimal("0"):
            raise DomainValidationError("unit_price must be strictly greater than zero.")


@dataclass(frozen=True)
class CalculatedLineItem:
    """Deterministically calculated line item ready for UBL 2.1 and PDF rendering."""

    description: str
    unit_code: str
    quantity: Decimal
    unit_value_excl_igv: Decimal
    unit_price_incl_igv: Decimal
    line_extension_amount: Decimal
    igv_amount: Decimal
    line_total_amount: Decimal


@dataclass(frozen=True)
class ReceiptTotals:
    """Aggregated deterministic totals for a PEN taxable receipt."""

    items: tuple[CalculatedLineItem, ...]
    op_gravada: Decimal
    total_igv: Decimal
    payable_total: Decimal
    currency: str = "PEN"
    igv_rate: Decimal = Decimal("0.18")
