"""Unit tests for the deterministic 18% IGV tax calculation engine (UC-01)."""

from decimal import Decimal
from typing import Any

import pytest

from solia.domain import (
    DomainValidationError,
    LineItemInput,
    calculate_receipt_totals,
)


class TestUC01DeterministicTaxCalculation:
    """Acceptance tests matching UC-01 scenarios in docs/02-requirements-bdd.md."""

    def test_tax_inclusive_exact_multiple_of_118(self) -> None:
        item = LineItemInput(
            description="Melamine desk",
            quantity=Decimal("2"),
            unit_price=Decimal("118.00"),
            igv_included=True,
        )

        result = calculate_receipt_totals([item])

        assert result.currency == "PEN"
        assert result.igv_rate == Decimal("0.18")
        assert len(result.items) == 1
        line = result.items[0]
        assert line.unit_value_excl_igv == Decimal("100.0000000000")
        assert line.unit_price_incl_igv == Decimal("118.00")
        assert line.line_extension_amount == Decimal("200.00")
        assert line.igv_amount == Decimal("36.00")
        assert line.line_total_amount == Decimal("236.00")
        assert result.op_gravada == Decimal("200.00")
        assert result.total_igv == Decimal("36.00")
        assert result.payable_total == Decimal("236.00")

    def test_repeating_decimal_rounding_without_cent_mismatch(self) -> None:
        item = LineItemInput(
            description="Standard coffee cup",
            quantity=Decimal("3"),
            unit_price=Decimal("10.00"),
            igv_included=True,
        )

        result = calculate_receipt_totals([item])

        assert result.op_gravada == Decimal("25.42")
        assert result.total_igv == Decimal("4.58")
        assert result.payable_total == Decimal("30.00")
        assert result.op_gravada + result.total_igv == Decimal("30.00")

    def test_single_unit_tax_inclusive_preserves_ten_decimal_unit_value(self) -> None:
        item = LineItemInput(
            description="Office chair",
            quantity=Decimal("1"),
            unit_price=Decimal("150.00"),
        )

        result = calculate_receipt_totals([item])

        line = result.items[0]
        assert line.unit_value_excl_igv == Decimal("127.1186440678")
        assert line.unit_price_incl_igv == Decimal("150.00")
        assert result.op_gravada == Decimal("127.12")
        assert result.total_igv == Decimal("22.88")
        assert result.payable_total == Decimal("150.00")

    def test_multi_unit_tax_inclusive_prevents_two_decimal_rounding_drift(self) -> None:
        item = LineItemInput(
            description="Office chair",
            quantity=Decimal("10"),
            unit_price=Decimal("150.00"),
            igv_included=True,
        )

        result = calculate_receipt_totals([item])

        line = result.items[0]
        assert line.unit_value_excl_igv == Decimal("127.1186440678")
        assert line.unit_price_incl_igv == Decimal("150.00")
        assert line.line_extension_amount == Decimal("1271.19")
        assert line.igv_amount == Decimal("228.81")
        assert line.line_total_amount == Decimal("1500.00")
        assert result.op_gravada == Decimal("1271.19")
        assert result.total_igv == Decimal("228.81")
        assert result.payable_total == Decimal("1500.00")

    def test_optional_tax_exclusive_input_adds_18_percent_igv(self) -> None:
        item = LineItemInput(
            description="Consulting hour",
            quantity=Decimal("1"),
            unit_price=Decimal("150.00"),
            igv_included=False,
            unit_code="ZZ",
        )

        result = calculate_receipt_totals([item])

        line = result.items[0]
        assert line.unit_code == "ZZ"
        assert line.unit_value_excl_igv == Decimal("150.0000000000")
        assert line.unit_price_incl_igv == Decimal("177.00")
        assert line.line_extension_amount == Decimal("150.00")
        assert line.igv_amount == Decimal("27.00")
        assert line.line_total_amount == Decimal("177.00")
        assert result.op_gravada == Decimal("150.00")
        assert result.total_igv == Decimal("27.00")
        assert result.payable_total == Decimal("177.00")


class TestMultiLineReceipts:
    """Tests for mixed multi-item receipts and exact document sum invariants."""

    def test_mixed_tax_inclusive_and_tax_exclusive_lines(self) -> None:
        items = [
            LineItemInput(
                description="  Melamine table  ",
                quantity=Decimal("2"),
                unit_price=Decimal("420.00"),
                igv_included=True,
            ),
            LineItemInput(
                description="Delivery service",
                quantity=Decimal("1"),
                unit_price=Decimal("50.00"),
                igv_included=False,
                unit_code="ZZ",
            ),
            LineItemInput(
                description="Screws pack",
                quantity=Decimal("3"),
                unit_price=Decimal("10.00"),
                igv_included=True,
            ),
        ]

        result = calculate_receipt_totals(items)

        assert len(result.items) == 3
        assert result.items[0].description == "Melamine table"

        expected_op_gravada = sum(
            (line.line_extension_amount for line in result.items), Decimal("0.00")
        )
        expected_igv = sum((line.igv_amount for line in result.items), Decimal("0.00"))
        expected_total = sum((line.line_total_amount for line in result.items), Decimal("0.00"))

        assert result.op_gravada == expected_op_gravada
        assert result.total_igv == expected_igv
        assert result.payable_total == expected_total
        assert result.op_gravada + result.total_igv == result.payable_total
        # 840.00 + 59.00 + 30.00 = 929.00
        assert result.payable_total == Decimal("929.00")


class TestDomainValidation:
    """Validation error cases enforcing strict invariants and banning floats."""

    def test_empty_items_list_raises_error(self) -> None:
        with pytest.raises(DomainValidationError, match="At least one line item"):
            calculate_receipt_totals([])

    @pytest.mark.parametrize("bad_quantity", [Decimal("0"), Decimal("-1"), Decimal("-0.01")])
    def test_non_positive_quantity_raises_error(self, bad_quantity: Decimal) -> None:
        with pytest.raises(DomainValidationError, match="quantity"):
            LineItemInput(
                description="Item",
                quantity=bad_quantity,
                unit_price=Decimal("10.00"),
            )

    @pytest.mark.parametrize("bad_price", [Decimal("0"), Decimal("-10.00"), Decimal("-0.01")])
    def test_non_positive_unit_price_raises_error(self, bad_price: Decimal) -> None:
        with pytest.raises(DomainValidationError, match="unit_price"):
            LineItemInput(
                description="Item",
                quantity=Decimal("1"),
                unit_price=bad_price,
            )

    @pytest.mark.parametrize("bad_description", ["", "   ", "\t\n"])
    def test_empty_description_raises_error(self, bad_description: str) -> None:
        with pytest.raises(DomainValidationError, match="description"):
            LineItemInput(
                description=bad_description,
                quantity=Decimal("1"),
                unit_price=Decimal("10.00"),
            )

    def test_empty_unit_code_raises_error(self) -> None:
        with pytest.raises(DomainValidationError, match="unit_code"):
            LineItemInput(
                description="Item",
                quantity=Decimal("1"),
                unit_price=Decimal("10.00"),
                unit_code="  ",
            )

    def test_float_quantity_is_rejected(self) -> None:
        bad_qty: Any = 2.0
        with pytest.raises(DomainValidationError, match="float"):
            LineItemInput(
                description="Item",
                quantity=bad_qty,
                unit_price=Decimal("10.00"),
            )

    def test_float_unit_price_is_rejected(self) -> None:
        bad_price: Any = 150.0
        with pytest.raises(DomainValidationError, match="float"):
            LineItemInput(
                description="Item",
                quantity=Decimal("1"),
                unit_price=bad_price,
            )

    def test_non_decimal_numeric_is_rejected(self) -> None:
        bad_price: Any = 150
        with pytest.raises(DomainValidationError, match="Decimal"):
            LineItemInput(
                description="Item",
                quantity=Decimal("1"),
                unit_price=bad_price,
            )

    @pytest.mark.parametrize("non_finite", [Decimal("NaN"), Decimal("Infinity")])
    def test_non_finite_decimal_is_rejected(self, non_finite: Decimal) -> None:
        with pytest.raises(DomainValidationError, match="finite"):
            LineItemInput(
                description="Item",
                quantity=Decimal("1"),
                unit_price=non_finite,
            )

    def test_float_igv_rate_is_rejected(self) -> None:
        item = LineItemInput(
            description="Item",
            quantity=Decimal("1"),
            unit_price=Decimal("100.00"),
        )
        bad_rate: Any = 0.18
        with pytest.raises(DomainValidationError, match="float"):
            calculate_receipt_totals([item], igv_rate=bad_rate)

    def test_non_decimal_igv_rate_is_rejected(self) -> None:
        item = LineItemInput(
            description="Item",
            quantity=Decimal("1"),
            unit_price=Decimal("100.00"),
        )
        bad_rate: Any = "0.18"
        with pytest.raises(DomainValidationError, match="Decimal"):
            calculate_receipt_totals([item], igv_rate=bad_rate)

    def test_negative_igv_rate_is_rejected(self) -> None:
        item = LineItemInput(
            description="Item",
            quantity=Decimal("1"),
            unit_price=Decimal("100.00"),
        )
        with pytest.raises(DomainValidationError, match="non-negative"):
            calculate_receipt_totals([item], igv_rate=Decimal("-0.18"))
