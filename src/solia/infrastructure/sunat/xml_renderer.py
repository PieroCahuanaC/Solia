"""Jinja2-based SUNAT UBL 2.1 XML renderer adapter."""

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from solia.domain.amount_words import amount_to_spanish_words
from solia.domain.models import Receipt

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_TWO_DECIMALS = Decimal("0.01")
_HUNDRED = Decimal("100")


class JinjaUblXmlRenderer:
    """Render domain Receipt aggregates into SUNAT-compliant UBL 2.1 XML."""

    def __init__(self, templates_dir: Path | None = None) -> None:
        loader_dir = templates_dir or _TEMPLATES_DIR
        self._env = Environment(
            loader=FileSystemLoader(str(loader_dir)),
            autoescape=True,
            undefined=StrictUndefined,
            trim_blocks=False,
            lstrip_blocks=False,
        )

    def render_invoice(self, receipt: Receipt) -> str:
        """Render a Factura (01) or Boleta (03) into an unsigned UBL 2.1 XML string."""
        template = self._env.get_template("invoice_ubl21.xml.j2")
        igv_percent = (receipt.totals.igv_rate * _HUNDRED).quantize(
            _TWO_DECIMALS, rounding=ROUND_HALF_UP
        )
        amount_in_words = amount_to_spanish_words(receipt.totals.payable_total)
        return template.render(
            receipt=receipt,
            igv_percent=f"{igv_percent:.2f}",
            amount_in_words=amount_in_words,
        )
