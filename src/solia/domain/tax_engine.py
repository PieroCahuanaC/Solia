"""Deterministic 18% IGV tax calculation engine for Peruvian electronic receipts."""

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from solia.domain.exceptions import DomainValidationError
from solia.domain.models import CalculatedLineItem, LineItemInput, ReceiptTotals

DEFAULT_IGV_RATE = Decimal("0.18")
_ONE = Decimal("1")
_ZERO_TWO_DECIMALS = Decimal("0.00")
_TWO_DECIMALS = Decimal("0.01")
_TEN_DECIMALS = Decimal("0.0000000001")


def _quantize_money(value: Decimal) -> Decimal:
    """Round monetary amounts to 2 decimal places using ROUND_HALF_UP."""
    return value.quantize(_TWO_DECIMALS, rounding=ROUND_HALF_UP)


def _quantize_unit_value(value: Decimal) -> Decimal:
    """Round UBL 2.1 tax-exclusive unit values to 10 decimal places using ROUND_HALF_UP."""
    return value.quantize(_TEN_DECIMALS, rounding=ROUND_HALF_UP)


def _validate_igv_rate(igv_rate: Decimal) -> Decimal:
    """Validate that the IGV rate is a finite non-negative Decimal."""
    if isinstance(igv_rate, float):
        raise DomainValidationError(
            "igv_rate must be a Decimal, not float; floating-point arithmetic is forbidden."
        )
    if not isinstance(igv_rate, Decimal):
        raise DomainValidationError("igv_rate must be a Decimal.")
    if not igv_rate.is_finite() or igv_rate < Decimal("0"):
        raise DomainValidationError("igv_rate must be a finite non-negative Decimal.")
    return igv_rate


def _calculate_line_item(item: LineItemInput, igv_rate: Decimal) -> CalculatedLineItem:
    """Compute tax-exclusive unit value, taxable base, IGV, and total for a single line."""
    tax_multiplier = _ONE + igv_rate

    if item.igv_included:
        unit_value_excl_igv = _quantize_unit_value(item.unit_price / tax_multiplier)
        unit_price_incl_igv = _quantize_money(item.unit_price)
        line_total_amount = _quantize_money(item.quantity * item.unit_price)
        line_extension_amount = _quantize_money(line_total_amount / tax_multiplier)
        igv_amount = _quantize_money(line_total_amount - line_extension_amount)
    else:
        unit_value_excl_igv = _quantize_unit_value(item.unit_price)
        line_extension_amount = _quantize_money(item.quantity * item.unit_price)
        igv_amount = _quantize_money(line_extension_amount * igv_rate)
        line_total_amount = _quantize_money(line_extension_amount + igv_amount)
        unit_price_incl_igv = _quantize_money(item.unit_price * tax_multiplier)

    return CalculatedLineItem(
        description=item.description.strip(),
        unit_code=item.unit_code.strip(),
        quantity=item.quantity,
        unit_value_excl_igv=unit_value_excl_igv,
        unit_price_incl_igv=unit_price_incl_igv,
        line_extension_amount=line_extension_amount,
        igv_amount=igv_amount,
        line_total_amount=line_total_amount,
    )


def calculate_receipt_totals(
    items: Sequence[LineItemInput],
    igv_rate: Decimal = DEFAULT_IGV_RATE,
) -> ReceiptTotals:
    """Calculate deterministic PEN receipt totals for one or more taxable line items.

    Args:
        items: Non-empty sequence of validated ``LineItemInput`` objects.
        igv_rate: Applicable IGV tax rate as a ``Decimal`` (defaults to ``Decimal("0.18")``).

    Returns:
        ``ReceiptTotals`` with per-line calculations and exact document-level totals.

    Raises:
        DomainValidationError: If ``items`` is empty or ``igv_rate`` is invalid.
    """
    if not items:
        raise DomainValidationError("At least one line item is required to calculate totals.")

    validated_rate = _validate_igv_rate(igv_rate)
    calculated_items = tuple(_calculate_line_item(item, validated_rate) for item in items)

    op_gravada = _quantize_money(
        sum((line.line_extension_amount for line in calculated_items), _ZERO_TWO_DECIMALS)
    )
    total_igv = _quantize_money(
        sum((line.igv_amount for line in calculated_items), _ZERO_TWO_DECIMALS)
    )
    payable_total = _quantize_money(op_gravada + total_igv)

    return ReceiptTotals(
        items=calculated_items,
        op_gravada=op_gravada,
        total_igv=total_igv,
        payable_total=payable_total,
        currency="PEN",
        igv_rate=validated_rate,
    )
