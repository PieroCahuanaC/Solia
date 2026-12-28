"""Unit tests for the pure-Python product catalog domain module (UC-07 / FR-11)."""

from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest

from solia.domain import (
    DomainValidationError,
    Product,
    evaluate_sale_price,
)


class TestProductInvariants:
    """Verify strict Decimal and min_price <= suggested_price domain invariants."""

    def test_valid_product_with_min_price_succeeds(self) -> None:
        product = Product(
            id=uuid4(),
            company_id=uuid4(),
            canonical_name="Silla ergonomica",
            category="Muebles",
            suggested_price=Decimal("150.00"),
            min_price=Decimal("130.00"),
        )
        assert product.canonical_name == "Silla ergonomica"
        assert product.min_price == Decimal("130.00")
        assert product.is_active is True

    def test_valid_product_without_min_price_or_category(self) -> None:
        product = Product(
            id=uuid4(),
            company_id=uuid4(),
            canonical_name="Mesa de melamina",
            category=None,
            suggested_price=Decimal("420.00"),
        )
        assert product.min_price is None
        assert product.category is None

    def test_min_price_above_suggested_price_raises_error(self) -> None:
        with pytest.raises(DomainValidationError, match="min_price cannot exceed"):
            Product(
                id=uuid4(),
                company_id=uuid4(),
                canonical_name="Silla",
                category=None,
                suggested_price=Decimal("100.00"),
                min_price=Decimal("120.00"),
            )

    @pytest.mark.parametrize("bad_name", ["", "   ", "\n"])
    def test_empty_canonical_name_raises_error(self, bad_name: str) -> None:
        with pytest.raises(DomainValidationError, match="canonical_name"):
            Product(
                id=uuid4(),
                company_id=uuid4(),
                canonical_name=bad_name,
                category=None,
                suggested_price=Decimal("50.00"),
            )

    def test_blank_category_raises_error(self) -> None:
        with pytest.raises(DomainValidationError, match="category"):
            Product(
                id=uuid4(),
                company_id=uuid4(),
                canonical_name="Silla",
                category="   ",
                suggested_price=Decimal("50.00"),
            )

    def test_float_prices_are_rejected(self) -> None:
        bad_price: Any = 150.0
        with pytest.raises(DomainValidationError, match="float"):
            Product(
                id=uuid4(),
                company_id=uuid4(),
                canonical_name="Silla",
                category=None,
                suggested_price=bad_price,
            )

    def test_non_decimal_non_finite_and_non_positive_prices_are_rejected(self) -> None:
        bad_int: Any = 150
        with pytest.raises(DomainValidationError, match="Decimal"):
            Product(
                id=uuid4(),
                company_id=uuid4(),
                canonical_name="Silla",
                category=None,
                suggested_price=bad_int,
            )
        with pytest.raises(DomainValidationError, match="finite"):
            Product(
                id=uuid4(),
                company_id=uuid4(),
                canonical_name="Silla",
                category=None,
                suggested_price=Decimal("NaN"),
            )
        with pytest.raises(DomainValidationError, match="greater than zero"):
            Product(
                id=uuid4(),
                company_id=uuid4(),
                canonical_name="Silla",
                category=None,
                suggested_price=Decimal("0.00"),
            )


class TestEvaluateSalePrice:
    """Verify non-blocking soft warning behavior for negotiated sale prices."""

    def test_below_min_price_returns_price_warning(self) -> None:
        product = Product(
            id=uuid4(),
            company_id=uuid4(),
            canonical_name="Silla ergonomica",
            category="Oficina",
            suggested_price=Decimal("150.00"),
            min_price=Decimal("130.00"),
        )

        warning = evaluate_sale_price(product, Decimal("125.00"))

        assert warning is not None
        assert warning.product_id == product.id
        assert warning.canonical_name == "Silla ergonomica"
        assert warning.min_price == Decimal("130.00")
        assert warning.offered_price == Decimal("125.00")
        assert "125.00" in warning.message
        assert "130.00" in warning.message

    @pytest.mark.parametrize("offered", [Decimal("130.00"), Decimal("145.00"), Decimal("180.00")])
    def test_at_or_above_min_price_returns_none(self, offered: Decimal) -> None:
        product = Product(
            id=uuid4(),
            company_id=uuid4(),
            canonical_name="Silla ergonomica",
            category=None,
            suggested_price=Decimal("150.00"),
            min_price=Decimal("130.00"),
        )
        assert evaluate_sale_price(product, offered) is None

    def test_product_without_min_price_returns_none(self) -> None:
        product = Product(
            id=uuid4(),
            company_id=uuid4(),
            canonical_name="Mesa",
            category=None,
            suggested_price=Decimal("200.00"),
            min_price=None,
        )
        assert evaluate_sale_price(product, Decimal("50.00")) is None
