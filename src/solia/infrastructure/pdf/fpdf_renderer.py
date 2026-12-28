"""Pure-Python SUNAT PDF + QR receipt renderer (Emprender SUNAT A4 default & 80mm ticket)."""

import io
from decimal import ROUND_HALF_UP, Decimal

import qrcode
from fpdf import FPDF
from fpdf.enums import XPos, YPos

from solia.application.ports.pdf import PdfFormat
from solia.domain.amount_words import amount_to_spanish_words
from solia.domain.models import CustomerIdType, DocumentType, Receipt
from solia.domain.qr import build_sunat_qr_payload

_TWO_DECIMALS = Decimal("0.01")

_DOCUMENT_TITLES: dict[DocumentType, str] = {
    DocumentType.FACTURA: "FACTURA ELECTRÓNICA",
    DocumentType.BOLETA: "BOLETA DE VENTA ELECTRÓNICA",
    DocumentType.CREDIT_NOTE: "NOTA DE CRÉDITO ELECTRÓNICA",
}

_CUSTOMER_ID_LABELS: dict[CustomerIdType, str] = {
    CustomerIdType.RUC: "RUC",
    CustomerIdType.DNI: "DNI",
    CustomerIdType.NONE: "Doc. Identidad",
}

_UNIT_LABELS: dict[str, str] = {
    "NIU": "UNIDAD",
    "ZZ": "SERVICIO",
}

_TYPOGRAPHY_REPLACEMENTS: dict[str, str] = {
    "\u2014": "-",  # em-dash
    "\u2013": "-",  # en-dash
    "\u2212": "-",  # minus sign
    "\u201c": '"',  # left double smart quote
    "\u201d": '"',  # right double smart quote
    "\u2018": "'",  # left single smart quote
    "\u2019": "'",  # right single smart quote
    "\u2026": "...",  # ellipsis
    "\u00a0": " ",  # non-breaking space
    "\u2022": "-",  # bullet
}


def _normalize_pdf_text(text: str) -> str:
    """Normalize typographic Unicode characters while preserving all Spanish Latin-1 accents."""
    normalized = text
    for src, dst in _TYPOGRAPHY_REPLACEMENTS.items():
        if src in normalized:
            normalized = normalized.replace(src, dst)
    return normalized.encode("latin-1", errors="replace").decode("latin-1")


def _format_money(amount: Decimal) -> str:
    """Format a Decimal monetary amount to 2 decimals with thousands commas."""
    quantized = amount.quantize(_TWO_DECIMALS, rounding=ROUND_HALF_UP)
    return f"{quantized:,.2f}"


def _format_qty_2dec(qty: Decimal) -> str:
    """Format quantity with 2 decimal places (Emprender SUNAT A4 style, e.g., 1.00)."""
    quantized = qty.quantize(_TWO_DECIMALS, rounding=ROUND_HALF_UP)
    return f"{quantized:,.2f}"


def _format_qty_compact(qty: Decimal) -> str:
    """Format quantity compactly for 80mm thermal tickets (e.g., 2 or 1.5)."""
    normalized = qty.normalize()
    text = format(normalized, "f")
    return text[:-2] if text.endswith(".0") else text


def _unit_label(unit_code: str) -> str:
    return _UNIT_LABELS.get(unit_code.upper(), unit_code.upper())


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
    """Render SUNAT-compliant A4 (Emprender SUNAT style) and 80mm thermal PDF receipts."""

    def generate(self, receipt: Receipt, pdf_format: PdfFormat = PdfFormat.A4) -> bytes:
        """Render PDF bytes for an ACCEPTED receipt (strictly enforces No-CDR, No-PDF)."""
        qr_payload = build_sunat_qr_payload(receipt)
        qr_buffer = _build_qr_png(qr_payload)

        if pdf_format == PdfFormat.TICKET_80MM:
            return self._render_ticket_80mm(receipt, qr_buffer)
        return self._render_a4(receipt, qr_buffer)

    def _render_a4(self, receipt: Receipt, qr_buffer: io.BytesIO) -> bytes:
        """Render a crisp B&W Emprender SUNAT style A4 invoice (210mm x 297mm)."""
        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_auto_page_break(auto=True, margin=14)
        pdf.set_margins(left=12, top=12, right=12)
        pdf.add_page()
        pdf.set_draw_color(40, 40, 40)
        pdf.set_text_color(20, 20, 20)

        left_x = 12.0
        usable_w = 186.0
        title = _DOCUMENT_TITLES[receipt.document_type]
        id_label = _CUSTOMER_ID_LABELS[receipt.customer.id_type]
        amount_words = amount_to_spanish_words(receipt.totals.payable_total)

        # --- Header: strict 2 non-overlapping columns ---
        top_y = pdf.get_y()
        left_col_w = 114.0
        box_x = left_x + left_col_w + 4.0  # 130mm
        box_w = usable_w - left_col_w - 4.0  # 68mm

        # Left column: company profile
        pdf.set_xy(left_x, top_y)
        pdf.set_font("Helvetica", "B", 11.5)
        pdf.multi_cell(
            left_col_w,
            5.4,
            _normalize_pdf_text(receipt.company.trade_name.upper()),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.set_x(left_x)
        pdf.set_font("Helvetica", "B", 9)
        pdf.multi_cell(
            left_col_w,
            4.5,
            _normalize_pdf_text(receipt.company.legal_name),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.set_x(left_x)
        pdf.set_font("Helvetica", "", 8.2)
        full_address = (
            f"{receipt.company.address}\n"
            f"{receipt.company.district} - {receipt.company.province} - "
            f"{receipt.company.department}"
        )
        pdf.multi_cell(
            left_col_w,
            4.0,
            _normalize_pdf_text(full_address),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        left_bottom = pdf.get_y()

        # Right column: bordered black box (title, RUC, number)
        pdf.set_xy(box_x + 2.0, top_y + 3.0)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.multi_cell(
            box_w - 4.0,
            4.6,
            _normalize_pdf_text(title),
            align="C",
            new_x=XPos.LEFT,
            new_y=YPos.NEXT,
        )
        pdf.set_xy(box_x + 2.0, pdf.get_y() + 1.5)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(
            box_w - 4.0,
            5.0,
            f"RUC: {receipt.company.ruc}",
            align="C",
            new_x=XPos.LEFT,
            new_y=YPos.NEXT,
        )
        pdf.set_xy(box_x + 2.0, pdf.get_y() + 1.0)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(
            box_w - 4.0,
            5.5,
            receipt.document_number,
            align="C",
            new_x=XPos.LEFT,
            new_y=YPos.NEXT,
        )
        right_bottom = max(top_y + 26.0, pdf.get_y() + 3.0)
        pdf.set_line_width(0.45)
        pdf.rect(box_x, top_y, box_w, right_bottom - top_y)
        pdf.set_line_width(0.2)

        pdf.set_y(max(left_bottom, right_bottom) + 5.0)

        # --- Metadata block (aligned label + colon style) ---
        meta_top = pdf.get_y()
        pdf.set_y(meta_top + 2.5)
        label_w = 38.0
        colon_w = 3.0
        value_w = usable_w - label_w - colon_w - 4.0

        customer_doc_display = (
            "-"
            if receipt.customer.id_type == CustomerIdType.NONE
            or not receipt.customer.id_number.strip()
            else receipt.customer.id_number.strip()
        )
        metadata_rows: list[tuple[str, str]] = [
            ("Fecha de Emisión", f"{receipt.issue_date:%d/%m/%Y}"),
            ("Señor(es)", receipt.customer.legal_name),
            (id_label, customer_doc_display),
            ("Tipo de Moneda", "SOLES"),
        ]
        if receipt.document_type == DocumentType.FACTURA:
            metadata_rows.append(("Forma de Pago", "Al Contado"))
        if receipt.document_type == DocumentType.CREDIT_NOTE:
            reason_code = (
                receipt.credit_note_reason_code.value if receipt.credit_note_reason_code else "01"
            )
            metadata_rows.append(("Doc. que modifica", receipt.reference_document_number or "-"))
            metadata_rows.append(
                ("Motivo", f"({reason_code}) {receipt.credit_note_reason_description or ''}")
            )

        for label, value in metadata_rows:
            row_y = pdf.get_y()
            pdf.set_xy(left_x + 2.0, row_y)
            pdf.set_font("Helvetica", "B", 8.5)
            pdf.cell(label_w, 4.8, _normalize_pdf_text(label), align="L")
            pdf.cell(colon_w, 4.8, ":", align="C")
            pdf.set_font("Helvetica", "", 8.5)
            pdf.multi_cell(
                value_w,
                4.8,
                _normalize_pdf_text(value),
                align="L",
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )

        meta_bottom = pdf.get_y() + 2.0
        pdf.rect(left_x, meta_top, usable_w, meta_bottom - meta_top)
        pdf.set_y(meta_bottom + 5.0)

        # --- Items Table (Emprender SUNAT accounting columns) ---
        col_qty = 22.0
        col_unit = 26.0
        col_desc = 82.0
        col_val_unit = 28.0
        col_amount = 28.0  # sum = 186.0mm

        pdf.set_fill_color(242, 242, 242)
        pdf.set_font("Helvetica", "B", 8.2)
        pdf.set_x(left_x)
        pdf.cell(col_qty, 7.0, "Cantidad", border=1, align="C", fill=True)
        pdf.cell(col_unit, 7.0, "Unidad Medida", border=1, align="C", fill=True)
        pdf.cell(col_desc, 7.0, _normalize_pdf_text("Descripción"), border=1, align="C", fill=True)
        pdf.cell(col_val_unit, 7.0, "Valor Unitario", border=1, align="C", fill=True)
        pdf.cell(
            col_amount,
            7.0,
            "Importe",
            border=1,
            align="C",
            fill=True,
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        pdf.set_font("Helvetica", "", 8.2)
        line_h = 4.4
        for item in receipt.totals.items:
            desc_text = _normalize_pdf_text(item.description)
            wrapped_lines = pdf.multi_cell(
                col_desc - 2.0,
                line_h,
                desc_text,
                dry_run=True,
                output="LINES",
            )
            num_lines = max(1, len(wrapped_lines) if isinstance(wrapped_lines, list) else 1)
            row_h = max(6.8, num_lines * line_h + 2.4)

            if pdf.get_y() + row_h > pdf.h - 55.0:
                pdf.add_page()

            row_y = pdf.get_y()
            pdf.rect(left_x, row_y, col_qty, row_h)
            pdf.rect(left_x + col_qty, row_y, col_unit, row_h)
            pdf.rect(left_x + col_qty + col_unit, row_y, col_desc, row_h)
            pdf.rect(left_x + col_qty + col_unit + col_desc, row_y, col_val_unit, row_h)
            pdf.rect(
                left_x + col_qty + col_unit + col_desc + col_val_unit,
                row_y,
                col_amount,
                row_h,
            )

            pdf.set_xy(left_x, row_y + 1.2)
            pdf.cell(col_qty - 1.5, line_h, _format_qty_2dec(item.quantity), align="R")

            pdf.set_xy(left_x + col_qty, row_y + 1.2)
            pdf.cell(col_unit, line_h, _normalize_pdf_text(_unit_label(item.unit_code)), align="C")

            pdf.set_xy(left_x + col_qty + col_unit + 1.0, row_y + 1.2)
            pdf.multi_cell(col_desc - 2.0, line_h, desc_text, align="L")

            pdf.set_xy(left_x + col_qty + col_unit + col_desc, row_y + 1.2)
            pdf.cell(
                col_val_unit - 1.5,
                line_h,
                _format_money(item.unit_value_excl_igv),
                align="R",
            )

            pdf.set_xy(left_x + col_qty + col_unit + col_desc + col_val_unit, row_y + 1.2)
            pdf.cell(
                col_amount - 1.5,
                line_h,
                _format_money(item.line_extension_amount),
                align="R",
            )

            pdf.set_y(row_y + row_h)

        pdf.ln(5.0)

        # --- Footer: balanced 2-column block ---
        if pdf.get_y() > pdf.h - 52.0:
            pdf.add_page()

        footer_y = pdf.get_y()
        left_footer_w = 112.0
        right_footer_x = left_x + left_footer_w + 4.0  # 128mm
        right_label_w = 38.0
        right_val_w = 32.0  # sum = 70mm

        # Left column: SON + QR + DigestValue + SEE legend
        pdf.set_xy(left_x, footer_y)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.multi_cell(left_footer_w, 4.5, _normalize_pdf_text(f"SON: {amount_words}"))

        qr_y = pdf.get_y() + 2.5
        qr_size = 26.0
        pdf.image(qr_buffer, x=left_x, y=qr_y, w=qr_size, h=qr_size)

        pdf.set_xy(left_x + qr_size + 3.0, qr_y + 1.0)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.cell(left_footer_w - qr_size - 3.0, 3.8, "Resumen (DigestValue):", new_y=YPos.NEXT)
        pdf.set_x(left_x + qr_size + 3.0)
        pdf.set_font("Helvetica", "", 7.2)
        pdf.multi_cell(
            left_footer_w - qr_size - 3.0,
            3.5,
            _normalize_pdf_text(
                f"{receipt.digest_value or ''}\n\n"
                f"Representación impresa de la {title}.\n"
                "Autorizado mediante SEE del Contribuyente.\n"
                "Consulte su validez en www.sunat.gob.pe"
            ),
        )

        # Right column: Totals table
        pdf.set_xy(right_footer_x, footer_y)
        pdf.set_font("Helvetica", "", 8.8)
        pdf.cell(right_label_w, 6.2, "Op. Gravada :", border=1, align="R")
        pdf.cell(
            right_val_w,
            6.2,
            f"S/ {_format_money(receipt.totals.op_gravada)}",
            border=1,
            align="R",
        )

        pdf.set_xy(right_footer_x, footer_y + 6.2)
        pdf.cell(right_label_w, 6.2, "IGV (18%) :", border=1, align="R")
        pdf.cell(
            right_val_w,
            6.2,
            f"S/ {_format_money(receipt.totals.total_igv)}",
            border=1,
            align="R",
        )

        pdf.set_xy(right_footer_x, footer_y + 12.4)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_fill_color(242, 242, 242)
        pdf.cell(right_label_w, 7.0, "Importe Total :", border=1, align="R", fill=True)
        pdf.cell(
            right_val_w,
            7.0,
            f"S/ {_format_money(receipt.totals.payable_total)}",
            border=1,
            align="R",
            fill=True,
        )

        return bytes(pdf.output())

    def _render_ticket_80mm(self, receipt: Receipt, qr_buffer: io.BytesIO) -> bytes:
        """Render a clean 80mm thermal ticket with zero column collisions."""
        extra_item_mm = sum(
            11 + max(0, (len(item.description) // 34) * 4) for item in receipt.totals.items
        )
        credit_note_mm = 18 if receipt.document_type == DocumentType.CREDIT_NOTE else 0
        payment_mm = 6 if receipt.document_type == DocumentType.FACTURA else 0
        page_height = max(175, 138 + extra_item_mm + credit_note_mm + payment_mm)

        pdf = FPDF(orientation="P", unit="mm", format=(80, page_height))
        pdf.set_auto_page_break(auto=False)
        pdf.set_margins(left=4, top=5, right=4)
        pdf.add_page()
        pdf.set_draw_color(50, 50, 50)
        pdf.set_text_color(20, 20, 20)

        usable_w = 72.0
        title = _DOCUMENT_TITLES[receipt.document_type]
        id_label = _CUSTOMER_ID_LABELS[receipt.customer.id_type]
        amount_words = amount_to_spanish_words(receipt.totals.payable_total)

        # Header
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.multi_cell(
            usable_w,
            4.4,
            _normalize_pdf_text(receipt.company.trade_name.upper()),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.set_font("Helvetica", "", 7.5)
        pdf.multi_cell(
            usable_w,
            3.6,
            _normalize_pdf_text(receipt.company.legal_name),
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
            _normalize_pdf_text(full_address),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        pdf.ln(1.5)
        pdf.line(4, pdf.get_y(), 76, pdf.get_y())
        pdf.ln(1.5)

        # Document title & number
        pdf.set_font("Helvetica", "B", 8.8)
        pdf.cell(
            usable_w,
            4.2,
            _normalize_pdf_text(title),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.cell(
            usable_w,
            4.6,
            receipt.document_number,
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        pdf.ln(1.5)
        pdf.line(4, pdf.get_y(), 76, pdf.get_y())
        pdf.ln(1.5)

        # Metadata
        pdf.set_font("Helvetica", "", 7.5)
        pdf.cell(
            usable_w,
            3.8,
            f"Fecha: {receipt.issue_date:%d/%m/%Y}   Hora: {receipt.issue_time:%H:%M:%S}",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.multi_cell(
            usable_w,
            3.8,
            _normalize_pdf_text(f"Señor(es): {receipt.customer.legal_name}"),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        customer_doc_display = (
            "-"
            if receipt.customer.id_type == CustomerIdType.NONE
            or not receipt.customer.id_number.strip()
            else receipt.customer.id_number.strip()
        )
        pdf.cell(
            usable_w,
            3.8,
            _normalize_pdf_text(f"{id_label}: {customer_doc_display}   Moneda: SOLES"),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        if receipt.document_type == DocumentType.FACTURA:
            pdf.cell(
                usable_w,
                3.8,
                "Forma de Pago: Al Contado",
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )
        if receipt.document_type == DocumentType.CREDIT_NOTE:
            reason_code = (
                receipt.credit_note_reason_code.value if receipt.credit_note_reason_code else "01"
            )
            pdf.ln(0.8)
            pdf.set_font("Helvetica", "B", 7.5)
            pdf.cell(
                usable_w,
                3.8,
                f"Doc. Modificado: {receipt.reference_document_number or '-'}",
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )
            pdf.set_font("Helvetica", "", 7.5)
            pdf.multi_cell(
                usable_w,
                3.6,
                _normalize_pdf_text(
                    f"Motivo ({reason_code}): {receipt.credit_note_reason_description or ''}"
                ),
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )

        pdf.ln(1.5)
        pdf.line(4, pdf.get_y(), 76, pdf.get_y())
        pdf.ln(1.0)

        # Items block (zero column collision: full-width wrapped description + qty/price line)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.cell(44, 4.0, _normalize_pdf_text("DESCRIPCIÓN / CANT x P.UNIT"), align="L")
        pdf.cell(28, 4.0, "IMPORTE", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.line(4, pdf.get_y(), 76, pdf.get_y())
        pdf.ln(1.2)

        for item in receipt.totals.items:
            pdf.set_font("Helvetica", "B", 7.5)
            pdf.multi_cell(
                usable_w,
                3.6,
                _normalize_pdf_text(item.description),
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )
            pdf.set_font("Helvetica", "", 7.5)
            qty_price = (
                f"{_format_qty_compact(item.quantity)} {_unit_label(item.unit_code)} "
                f"x S/ {_format_money(item.unit_price_incl_igv)}"
            )
            pdf.cell(44, 3.8, _normalize_pdf_text(qty_price), align="L")
            pdf.cell(
                28,
                3.8,
                f"S/ {_format_money(item.line_total_amount)}",
                align="R",
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )
            pdf.ln(0.8)

        pdf.line(4, pdf.get_y(), 76, pdf.get_y())
        pdf.ln(1.5)

        # Clean 2-column totals (40mm label + 32mm value = 72mm)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(40, 4.2, "OP. GRAVADA:", align="R")
        pdf.cell(
            32,
            4.2,
            f"S/ {_format_money(receipt.totals.op_gravada)}",
            align="R",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.cell(40, 4.2, "IGV (18%):", align="R")
        pdf.cell(
            32,
            4.2,
            f"S/ {_format_money(receipt.totals.total_igv)}",
            align="R",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.set_font("Helvetica", "B", 8.8)
        pdf.cell(40, 4.8, "IMPORTE TOTAL:", align="R")
        pdf.cell(
            32,
            4.8,
            f"S/ {_format_money(receipt.totals.payable_total)}",
            align="R",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        pdf.ln(1.8)
        pdf.set_font("Helvetica", "B", 7)
        pdf.multi_cell(
            usable_w,
            3.5,
            _normalize_pdf_text(f"SON: {amount_words}"),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        # Centered QR & legal footer
        pdf.ln(2.0)
        qr_size = 28.0
        qr_x = (80.0 - qr_size) / 2.0
        qr_y = pdf.get_y()
        pdf.image(qr_buffer, x=qr_x, y=qr_y, w=qr_size, h=qr_size)
        pdf.set_y(qr_y + qr_size + 2.0)

        pdf.set_font("Helvetica", "", 6.5)
        pdf.multi_cell(
            usable_w,
            3.2,
            _normalize_pdf_text(f"Resumen: {receipt.digest_value or ''}"),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.ln(1.0)
        pdf.multi_cell(
            usable_w,
            3.2,
            _normalize_pdf_text(
                f"Representación impresa de la {title}. "
                "Autorizado mediante SEE del Contribuyente. Consulte en www.sunat.gob.pe"
            ),
            align="C",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

        return bytes(pdf.output())
