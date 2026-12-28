"""Pure-Python SUNAT PDF + QR receipt renderer built on fpdf2 and qrcode."""

import io
from decimal import Decimal

import qrcode
from fpdf import FPDF
from fpdf.enums import XPos, YPos

from solia.application.ports.pdf import PdfFormat
from solia.domain.amount_words import amount_to_spanish_words
from solia.domain.models import CustomerIdType, DocumentType, Receipt
from solia.domain.qr import build_sunat_qr_payload

_DOCUMENT_TITLES: dict[DocumentType, str] = {
    DocumentType.FACTURA: "FACTURA ELECTRÓNICA",
    DocumentType.BOLETA: "BOLETA DE VENTA ELECTRÓNICA",
    DocumentType.CREDIT_NOTE: "NOTA DE CRÉDITO ELECTRÓNICA",
}

_CUSTOMER_ID_LABELS: dict[CustomerIdType, str] = {
    CustomerIdType.RUC: "RUC",
    CustomerIdType.DNI: "DNI",
    CustomerIdType.NONE: "DOC.",
}


def _safe_latin1(text: str) -> str:
    """Preserve all Spanish accents while replacing characters outside ISO-8859-1."""
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _format_qty(qty: Decimal) -> str:
    normalized = qty.normalize()
    text = format(normalized, "f")
    return text[:-2] if text.endswith(".0") else text


def _build_qr_png(payload: str) -> io.BytesIO:
    """Generate an in-memory PNG QR code image from the official SUNAT pipe payload."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=6,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer


class FpdfReceiptRenderer:
    """Render SUNAT-compliant 80mm thermal tickets and A4 invoices using pure-Python fpdf2."""

    def generate(self, receipt: Receipt, pdf_format: PdfFormat = PdfFormat.TICKET_80MM) -> bytes:
        """Render PDF bytes for an ACCEPTED receipt (strictly enforces No-CDR, No-PDF)."""
        qr_payload = build_sunat_qr_payload(receipt)
        qr_buffer = _build_qr_png(qr_payload)

        if pdf_format == PdfFormat.A4:
            return self._render_a4(receipt, qr_buffer)
        return self._render_ticket_80mm(receipt, qr_buffer)

    def _render_ticket_80mm(self, receipt: Receipt, qr_buffer: io.BytesIO) -> bytes:
        """Render an 80mm thermal ticket optimized for mobile viewing and WhatsApp sharing."""
        extra_item_mm = sum(
            10 + max(0, (len(item.description) // 32) * 4) for item in receipt.totals.items
        )
        credit_note_mm = 18 if receipt.document_type == DocumentType.CREDIT_NOTE else 0
        payment_mm = 6 if receipt.document_type == DocumentType.FACTURA else 0
        page_height = max(165, 130 + extra_item_mm + credit_note_mm + payment_mm)

        pdf = FPDF(orientation="P", unit="mm", format=(80, page_height))
        pdf.set_auto_page_break(auto=False)
        pdf.set_margins(left=4, top=5, right=4)
        pdf.add_page()

        usable_w = 72.0
        title = _DOCUMENT_TITLES[receipt.document_type]
        id_label = _CUSTOMER_ID_LABELS[receipt.customer.id_type]
        amount_words = amount_to_spanish_words(receipt.totals.payable_total)

        # Company header
        pdf.set_font("Helvetica", "B", 10)
        pdf.multi_cell(
            usable_w,
            4.5,
            _safe_latin1(receipt.company.trade_name),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.set_font("Helvetica", "", 7.5)
        pdf.multi_cell(
            usable_w,
            3.6,
            _safe_latin1(receipt.company.legal_name),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.cell(
            usable_w,
            3.8,
            f"RUC: {receipt.company.ruc}",
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        full_address = (
            f"{receipt.company.address} - {receipt.company.district}, "
            f"{receipt.company.province}, {receipt.company.department}"
        )
        pdf.multi_cell(
            usable_w,
            3.4,
            _safe_latin1(full_address),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        pdf.ln(1.5)
        pdf.line(4, pdf.get_y(), 76, pdf.get_y())
        pdf.ln(1.5)

        # Document title and number
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(
            usable_w,
            4.2,
            _safe_latin1(title),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.cell(
            usable_w,
            4.5,
            receipt.document_number,
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        pdf.ln(1.5)
        pdf.line(4, pdf.get_y(), 76, pdf.get_y())
        pdf.ln(1.5)

        # Metadata & customer
        pdf.set_font("Helvetica", "", 7.5)
        pdf.cell(
            usable_w,
            3.6,
            f"Fecha: {receipt.issue_date:%Y-%m-%d}  Hora: {receipt.issue_time:%H:%M:%S}",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.multi_cell(
            usable_w,
            3.6,
            _safe_latin1(f"Cliente: {receipt.customer.legal_name}"),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.cell(
            usable_w,
            3.6,
            _safe_latin1(f"{id_label}: {receipt.customer.id_number}   Moneda: PEN (S/)"),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        if receipt.document_type == DocumentType.FACTURA:
            pdf.cell(
                usable_w,
                3.6,
                "Forma de Pago: CONTADO",
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )

        if receipt.document_type == DocumentType.CREDIT_NOTE:
            reason_code = (
                receipt.credit_note_reason_code.value if receipt.credit_note_reason_code else "01"
            )
            pdf.ln(1)
            pdf.set_font("Helvetica", "B", 7.5)
            pdf.cell(
                usable_w,
                3.6,
                f"Doc. Modificado: {receipt.reference_document_number or '-'}",
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )
            pdf.set_font("Helvetica", "", 7.5)
            pdf.multi_cell(
                usable_w,
                3.6,
                _safe_latin1(
                    f"Motivo ({reason_code}): {receipt.credit_note_reason_description or ''}"
                ),
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )

        pdf.ln(1.5)
        pdf.line(4, pdf.get_y(), 76, pdf.get_y())
        pdf.ln(1)

        # Item table header
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.cell(10, 4, "CANT", align="L")
        pdf.cell(34, 4, "DESCRIPCIÓN", align="L")
        pdf.cell(14, 4, "P.UNIT", align="R")
        pdf.cell(14, 4, "TOTAL", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.line(4, pdf.get_y(), 76, pdf.get_y())
        pdf.ln(1)

        # Line items
        pdf.set_font("Helvetica", "", 7.5)
        for item in receipt.totals.items:
            pdf.multi_cell(
                usable_w,
                3.5,
                _safe_latin1(item.description),
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )
            qty_text = f"{_format_qty(item.quantity)} {item.unit_code}"
            pdf.cell(28, 3.6, _safe_latin1(qty_text), align="L")
            pdf.cell(22, 3.6, f"S/ {item.unit_price_incl_igv:.2f}", align="R")
            pdf.cell(
                22,
                3.6,
                f"S/ {item.line_total_amount:.2f}",
                align="R",
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )

        pdf.ln(1)
        pdf.line(4, pdf.get_y(), 76, pdf.get_y())
        pdf.ln(1.5)

        # Totals block
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(44, 4, "OP. GRAVADA:", align="R")
        pdf.cell(
            28,
            4,
            f"S/ {receipt.totals.op_gravada:.2f}",
            align="R",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.cell(44, 4, "IGV (18%):", align="R")
        pdf.cell(
            28,
            4,
            f"S/ {receipt.totals.total_igv:.2f}",
            align="R",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(44, 4.8, "IMPORTE TOTAL:", align="R")
        pdf.cell(
            28,
            4.8,
            f"S/ {receipt.totals.payable_total:.2f}",
            align="R",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        pdf.ln(1.5)
        pdf.set_font("Helvetica", "B", 7)
        pdf.multi_cell(
            usable_w,
            3.4,
            _safe_latin1(f"SON: {amount_words}"),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        # QR & Digest footer
        pdf.ln(2)
        qr_size = 28.0
        qr_x = (80.0 - qr_size) / 2.0
        qr_y = pdf.get_y()
        pdf.image(qr_buffer, x=qr_x, y=qr_y, w=qr_size, h=qr_size)
        pdf.set_y(qr_y + qr_size + 2)

        pdf.set_font("Helvetica", "", 6.5)
        pdf.multi_cell(
            usable_w,
            3.2,
            _safe_latin1(f"Resumen: {receipt.digest_value or ''}"),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.ln(1)
        pdf.multi_cell(
            usable_w,
            3.2,
            _safe_latin1(
                f"Representación impresa de la {title}. "
                "Autorizado mediante SEE del Contribuyente. Consulte en www.sunat.gob.pe"
            ),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        return bytes(pdf.output())

    def _render_a4(self, receipt: Receipt, qr_buffer: io.BytesIO) -> bytes:
        """Render a structured A4 business invoice (210mm x 297mm)."""
        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.set_margins(left=15, top=15, right=15)
        pdf.add_page()

        usable_w = 180.0
        title = _DOCUMENT_TITLES[receipt.document_type]
        id_label = _CUSTOMER_ID_LABELS[receipt.customer.id_type]
        amount_words = amount_to_spanish_words(receipt.totals.payable_total)

        top_y = pdf.get_y()

        # Left column: company profile
        pdf.set_xy(15, top_y)
        pdf.set_font("Helvetica", "B", 13)
        pdf.multi_cell(108, 6, _safe_latin1(receipt.company.trade_name))
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.multi_cell(108, 4.8, _safe_latin1(receipt.company.legal_name))
        pdf.set_font("Helvetica", "", 8.5)
        full_address = (
            f"{receipt.company.address}\n"
            f"{receipt.company.district} - {receipt.company.province} - "
            f"{receipt.company.department}"
        )
        pdf.multi_cell(108, 4.2, _safe_latin1(full_address))
        left_bottom = pdf.get_y()

        # Right box: RUC + Document Title + Series-Correlative
        box_x = 128.0
        box_w = 67.0
        box_h = 28.0
        pdf.rect(box_x, top_y, box_w, box_h)
        pdf.set_xy(box_x, top_y + 3)
        pdf.set_font("Helvetica", "B", 10.5)
        pdf.cell(box_w, 5.5, f"R.U.C. {receipt.company.ruc}", align="C", new_y=YPos.NEXT)
        pdf.set_x(box_x)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.multi_cell(box_w, 4.5, _safe_latin1(title), align="C")
        pdf.set_x(box_x)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(box_w, 6, receipt.document_number, align="C")

        pdf.set_y(max(left_bottom, top_y + box_h) + 6)

        # Customer & emission metadata box
        meta_y = pdf.get_y()
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(
            115,
            5.2,
            _safe_latin1(f"Cliente: {receipt.customer.legal_name}"),
        )
        pdf.cell(
            65,
            5.2,
            f"Fecha Emisión: {receipt.issue_date:%Y-%m-%d}",
            align="R",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.cell(
            115,
            5.2,
            _safe_latin1(f"{id_label}: {receipt.customer.id_number}"),
        )
        pdf.cell(
            65,
            5.2,
            f"Hora: {receipt.issue_time:%H:%M:%S}   Moneda: PEN (S/)",
            align="R",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        if receipt.document_type == DocumentType.FACTURA:
            pdf.cell(
                usable_w,
                5.2,
                "Forma de Pago: CONTADO",
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )

        if receipt.document_type == DocumentType.CREDIT_NOTE:
            reason_code = (
                receipt.credit_note_reason_code.value if receipt.credit_note_reason_code else "01"
            )
            pdf.set_font("Helvetica", "B", 9)
            pdf.cell(
                usable_w,
                5.2,
                _safe_latin1(
                    f"Documento que modifica: {receipt.reference_document_number or '-'}   |   "
                    f"Motivo ({reason_code}): {receipt.credit_note_reason_description or ''}"
                ),
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )

        meta_end = pdf.get_y() + 1
        pdf.rect(15, meta_y - 1.5, usable_w, meta_end - meta_y + 2.5)
        pdf.set_y(meta_end + 5)

        # Itemized table header
        pdf.set_fill_color(240, 240, 240)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.cell(18, 7, "CANT.", border=1, align="C", fill=True)
        pdf.cell(18, 7, "UND.", border=1, align="C", fill=True)
        pdf.cell(84, 7, "DESCRIPCIÓN", border=1, align="L", fill=True)
        pdf.cell(30, 7, "P. UNIT (S/)", border=1, align="R", fill=True)
        pdf.cell(
            30,
            7,
            "IMPORTE (S/)",
            border=1,
            align="R",
            fill=True,
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        # Item rows
        pdf.set_font("Helvetica", "", 8.5)
        for item in receipt.totals.items:
            pdf.cell(18, 6.5, _format_qty(item.quantity), border=1, align="C")
            pdf.cell(18, 6.5, _safe_latin1(item.unit_code), border=1, align="C")
            pdf.cell(84, 6.5, _safe_latin1(item.description[:55]), border=1, align="L")
            pdf.cell(30, 6.5, f"{item.unit_price_incl_igv:.2f}", border=1, align="R")
            pdf.cell(
                30,
                6.5,
                f"{item.line_total_amount:.2f}",
                border=1,
                align="R",
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )

        pdf.ln(5)

        # Footer left: SON + QR + digest; Footer right: totals box
        footer_y = pdf.get_y()
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_xy(15, footer_y)
        pdf.multi_cell(110, 4.5, _safe_latin1(f"SON: {amount_words}"))

        # Totals box on right
        pdf.set_xy(130, footer_y)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(35, 6, "OP. GRAVADA:", border=1, align="R")
        pdf.cell(30, 6, f"S/ {receipt.totals.op_gravada:.2f}", border=1, align="R")
        pdf.set_xy(130, footer_y + 6)
        pdf.cell(35, 6, "IGV (18%):", border=1, align="R")
        pdf.cell(30, 6, f"S/ {receipt.totals.total_igv:.2f}", border=1, align="R")
        pdf.set_xy(130, footer_y + 12)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(35, 7, "IMPORTE TOTAL:", border=1, align="R")
        pdf.cell(30, 7, f"S/ {receipt.totals.payable_total:.2f}", border=1, align="R")

        # QR + legal footer
        qr_y = footer_y + 12
        pdf.image(qr_buffer, x=15, y=qr_y, w=32, h=32)
        pdf.set_xy(50, qr_y + 4)
        pdf.set_font("Helvetica", "", 8)
        pdf.multi_cell(
            78,
            4.2,
            _safe_latin1(
                f"Resumen (DigestValue):\n{receipt.digest_value or ''}\n\n"
                f"Representación impresa de la {title}.\n"
                "Consulte su validez en www.sunat.gob.pe"
            ),
        )

        return bytes(pdf.output())
