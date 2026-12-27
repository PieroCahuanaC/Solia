"""Unit tests for the pure-Python Spanish amount-to-words converter."""

from decimal import Decimal
from typing import Any

import pytest

from solia.domain import DomainValidationError, amount_to_spanish_words


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (Decimal("0.00"), "CERO CON 00/100 SOLES"),
        (Decimal("0.50"), "CERO CON 50/100 SOLES"),
        (Decimal("1.00"), "UNO CON 00/100 SOLES"),
        (Decimal("30.00"), "TREINTA CON 00/100 SOLES"),
        (Decimal("100.00"), "CIEN CON 00/100 SOLES"),
        (Decimal("150.00"), "CIENTO CINCUENTA CON 00/100 SOLES"),
        (Decimal("236.00"), "DOSCIENTOS TREINTA Y SEIS CON 00/100 SOLES"),
        (Decimal("1000.00"), "MIL CON 00/100 SOLES"),
        (Decimal("1500.00"), "MIL QUINIENTOS CON 00/100 SOLES"),
        (Decimal("21000.99"), "VEINTIUN MIL CON 99/100 SOLES"),
        (Decimal("101000.00"), "CIENTO UN MIL CON 00/100 SOLES"),
        (Decimal("31045.05"), "TREINTA Y UN MIL CUARENTA Y CINCO CON 05/100 SOLES"),
        (Decimal("1000000.00"), "UN MILLON CON 00/100 SOLES"),
        (Decimal("2500123.45"), "DOS MILLONES QUINIENTOS MIL CIENTO VEINTITRES CON 45/100 SOLES"),
    ],
)
def test_amount_to_spanish_words_formats_correctly(amount: Decimal, expected: str) -> None:
    assert amount_to_spanish_words(amount) == expected


def test_amount_to_spanish_words_rejects_float() -> None:
    bad_amount: Any = 150.0
    with pytest.raises(DomainValidationError, match="float"):
        amount_to_spanish_words(bad_amount)


def test_amount_to_spanish_words_rejects_negative_and_non_finite() -> None:
    with pytest.raises(DomainValidationError, match="non-negative"):
        amount_to_spanish_words(Decimal("-1.00"))
    with pytest.raises(DomainValidationError, match="finite"):
        amount_to_spanish_words(Decimal("NaN"))
    with pytest.raises(DomainValidationError, match="maximum"):
        amount_to_spanish_words(Decimal("1000000000.00"))
