"""Pure-Python Spanish amount-to-words converter for UBL 2.1 Note (languageLocaleID=1000)."""

from decimal import ROUND_HALF_UP, Decimal

from solia.domain.exceptions import DomainValidationError

_TWO_DECIMALS = Decimal("0.01")

_UNITS: tuple[str, ...] = (
    "",
    "UNO",
    "DOS",
    "TRES",
    "CUATRO",
    "CINCO",
    "SEIS",
    "SIETE",
    "OCHO",
    "NUEVE",
    "DIEZ",
    "ONCE",
    "DOCE",
    "TRECE",
    "CATORCE",
    "QUINCE",
    "DIECISEIS",
    "DIECISIETE",
    "DIECIOCHO",
    "DIECINUEVE",
    "VEINTE",
    "VEINTIUNO",
    "VEINTIDOS",
    "VEINTITRES",
    "VEINTICUATRO",
    "VEINTICINCO",
    "VEINTISEIS",
    "VEINTISIETE",
    "VEINTIOCHO",
    "VEINTINUEVE",
)

_TENS: tuple[str, ...] = (
    "",
    "",
    "",
    "TREINTA",
    "CUARENTA",
    "CINCUENTA",
    "SESENTA",
    "SETENTA",
    "OCHENTA",
    "NOVENTA",
)

_HUNDREDS: tuple[str, ...] = (
    "",
    "CIENTO",
    "DOSCIENTOS",
    "TRESCIENTOS",
    "CUATROCIENTOS",
    "QUINIENTOS",
    "SEISCIENTOS",
    "SETECIENTOS",
    "OCHOCIENTOS",
    "NOVECIENTOS",
)


def _convert_under_thousand(number: int, *, apocope: bool = False) -> str:
    """Convert an integer in [1, 999] into uppercase Spanish words."""
    if number == 100:
        return "CIEN"

    parts: list[str] = []
    hundreds, remainder = divmod(number, 100)
    if hundreds:
        parts.append(_HUNDREDS[hundreds])

    if remainder > 0:
        if remainder < 30:
            word = _UNITS[remainder]
            if apocope and remainder == 1:
                word = "UN"
            elif apocope and remainder == 21:
                word = "VEINTIUN"
            parts.append(word)
        else:
            tens, units = divmod(remainder, 10)
            if units == 0:
                parts.append(_TENS[tens])
            else:
                unit_word = "UN" if apocope and units == 1 else _UNITS[units]
                parts.append(f"{_TENS[tens]} Y {unit_word}")

    return " ".join(parts)


def _convert_integer(number: int) -> str:
    """Convert a non-negative integer (< 1_000_000_000) into uppercase Spanish words."""
    if number == 0:
        return "CERO"

    parts: list[str] = []
    millions, remainder = divmod(number, 1_000_000)
    if millions == 1:
        parts.append("UN MILLON")
    elif millions > 1:
        parts.append(f"{_convert_under_thousand(millions, apocope=True)} MILLONES")

    thousands, under_thousand = divmod(remainder, 1_000)
    if thousands == 1:
        parts.append("MIL")
    elif thousands > 1:
        parts.append(f"{_convert_under_thousand(thousands, apocope=True)} MIL")

    if under_thousand > 0:
        parts.append(_convert_under_thousand(under_thousand, apocope=False))

    return " ".join(parts)


def amount_to_spanish_words(amount: Decimal, currency_name: str = "SOLES") -> str:
    """Format a non-negative Decimal monetary amount in SUNAT Spanish words format.

    Example:
        ``amount_to_spanish_words(Decimal("1500.00"))`` -> ``"MIL QUINIENTOS CON 00/100 SOLES"``
    """
    if isinstance(amount, float):
        raise DomainValidationError(
            "amount must be a Decimal, not float; floating-point arithmetic is forbidden."
        )
    if not isinstance(amount, Decimal) or not amount.is_finite():
        raise DomainValidationError("amount must be a finite Decimal.")
    if amount < Decimal("0"):
        raise DomainValidationError("amount must be non-negative.")

    quantized = amount.quantize(_TWO_DECIMALS, rounding=ROUND_HALF_UP)
    integer_part = int(quantized)
    cents = int((quantized - Decimal(integer_part)) * 100)

    if integer_part >= 1_000_000_000:
        raise DomainValidationError("amount exceeds supported maximum (999,999,999.99).")

    words = _convert_integer(integer_part)
    return f"{words} CON {cents:02d}/100 {currency_name.upper()}"
