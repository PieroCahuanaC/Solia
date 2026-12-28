"""Hexagonal port for generating SUNAT-compliant receipt PDFs with QR codes."""

from enum import StrEnum
from typing import Protocol

from solia.domain.models import Receipt


class PdfFormat(StrEnum):
    """Supported printable and mobile-shareable PDF layouts."""

    A4 = "a4"
    TICKET_80MM = "80mm"


class PdfGeneratorPort(Protocol):
    """Port for rendering ACCEPTED electronic receipts into PDF documents."""

    def generate(self, receipt: Receipt, pdf_format: PdfFormat = PdfFormat.A4) -> bytes:
        """Render a PDF for an ACCEPTED receipt (enforcing No-CDR, No-PDF)."""
        ...
