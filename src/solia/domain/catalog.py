"""Pure-Python product catalog value objects and soft min_price guardrail evaluation."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from solia.domain.exceptions import DomainValidationError

_TWO_DECIMALS = Decimal("0.01")


def _require_positive_decimal(value: object, field_name: str) -> Decimal:
    """Validate that a monetary input is a strictly positive finite Decimal (never float)."""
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


@dataclass(frozen=True)
class Product:
    """Canonical per-RUC catalog item with optional soft min_price floor."""

    id: UUID
    company_id: UUID
    canonical_name: str
    category: str | None
    suggested_price: Decimal
    min_price: Decimal | None = None
    is_active: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.canonical_name, str) or not self.canonical_name.strip():
            raise DomainValidationError("canonical_name must be a non-empty string.")
        if self.category is not None and (
            not isinstance(self.category, str) or not self.category.strip()
        ):
            raise DomainValidationError("category must be None or a non-empty string.")

        suggested = _require_positive_decimal(self.suggested_price, "suggested_price")
        if self.min_price is not None:
            minimum = _require_positive_decimal(self.min_price, "min_price")
            if minimum > suggested:
                raise DomainValidationError(
                    "min_price cannot exceed suggested_price."
                )


@dataclass(frozen=True)
class PriceWarning:
    """Non-blocking warning raised when a negotiated sale price falls below min_price."""

    product_id: UUID
    canonical_name: str
    min_price: Decimal
    offered_price: Decimal
    message: str


def evaluate_sale_price(product: Product, offered_price: Decimal) -> PriceWarning | None:
    """Evaluate a negotiated sale price against a product's optional soft min_price floor.

    Returns a non-blocking ``PriceWarning`` when ``offered_price < product.min_price``,
    or ``None`` otherwise.
    """
    validated_offered = _require_positive_decimal(offered_price, "offered_price")
    if product.min_price is None:
        return None
    if validated_offered < product.min_price:
        min_fmt = product.min_price.quantize(_TWO_DECIMALS, rounding=ROUND_HALF_UP)
        offered_fmt = validated_offered.quantize(_TWO_DECIMALS, rounding=ROUND_HALF_UP)
        return PriceWarning(
            product_id=product.id,
            canonical_name=product.canonical_name,
            min_price=product.min_price,
            offered_price=validated_offered,
            message=(
                f"Offered price S/ {offered_fmt} for '{product.canonical_name}' "
                f"is below minimum price S/ {min_fmt}."
            ),
        )
    return None
