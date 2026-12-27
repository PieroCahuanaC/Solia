"""Jinja2-based SUNAT UBL 2.1 XML renderer adapter."""

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from solia.domain.amount_words import amount_to_spanish_words
from solia.domain.models import DocumentType, Receipt

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_TWO_DECIMALS = Decimal("0.01")
_HUNDRED = Decimal("100")

_TEMPLATE_BY_DOCUMENT_TYPE: dict[DocumentType, str] = {
    DocumentType.FACTURA: "invoice_ubl21.xml.j2",
    DocumentType.BOLETA: "invoice_ubl21.xml.j2",
    DocumentType.CREDIT_NOTE: "credit_note_ubl21.xml.j2",
}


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

    def render(self, receipt: Receipt) -> str:
        """Render a Factura (01), Boleta (03), or Credit Note (07) into unsigned UBL 2.1 XML."""
        template_name = _TEMPLATE_BY_DOCUMENT_TYPE[receipt.document_type]
        template = self._env.get_template(template_name)
        igv_percent = (receipt.totals.igv_rate * _HUNDRED).quantize(
            _TWO_DECIMALS, rounding=ROUND_HALF_UP
        )
        amount_in_words = amount_to_spanish_words(receipt.totals.payable_total)
        return template.render(
            receipt=receipt,
            igv_percent=f"{igv_percent:.2f}",
            amount_in_words=amount_in_words,
        )

    def render_invoice(self, receipt: Receipt) -> str:
        """Backward-compatible alias for rendering an Invoice (01) or Boleta (03)."""
        return self.render(receipt)
