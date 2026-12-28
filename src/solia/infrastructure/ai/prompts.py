"""Shared HITL AI prompt templates and Pydantic extraction schema for Solia."""

import json
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, Field

from solia.domain.catalog import Product
from solia.domain.drafting import AiExtractedIntent, DraftedLineItem
from solia.domain.exceptions import DomainValidationError
from solia.domain.models import CustomerIdType, DocumentType


def _coerce_numeric_str(value: object) -> str:
    """Coerce JSON number or string into an exact decimal string without float arithmetic."""
    if value is None:
        return ""
    return str(value).strip()


NumericStr = Annotated[str, BeforeValidator(_coerce_numeric_str)]


class ExtractedLineItemSchema(BaseModel):
    """Schema for a single line item extracted by an LLM."""

    description: str = Field(
        ...,
        description="Clean uppercase or title-case Spanish product/service description.",
    )
    quantity: NumericStr = Field(
        ...,
        description="Positive decimal quantity as string (e.g. '1', '2', '10').",
    )
    unit_price: NumericStr = Field(
        ...,
        description="Unit price in PEN as decimal string (e.g. '360.00'). NEVER total price.",
    )
    igv_included: bool = Field(
        default=True,
        description=(
            "True by default in Peru; set False ONLY if user explicitly says '+ IGV' or 'más IGV'."
        ),
    )
    matched_product_id: str | None = Field(
        default=None,
        description=(
            "Exact UUID string from the provided catalog if item matches an existing product; "
            "else null."
        ),
    )
    suggested_new_product: bool = Field(
        default=False,
        description="True ONLY when item is genuinely not in the provided catalog.",
    )
    suggested_category: str | None = Field(
        default=None,
        description=(
            "Short category suggestion (e.g. 'Dormitorio', 'Sillas') when "
            "suggested_new_product=True."
        ),
    )


class AiDraftExtractionSchema(BaseModel):
    """Strict Structured Output schema returned by Gemini or Groq (zero calculated totals)."""

    document_type: Literal["01", "03"] = Field(
        default="03",
        description="'01' for Factura (B2B / RUC), '03' for Boleta de Venta (default).",
    )
    customer_id_type: Literal["1", "6", "-"] | None = Field(
        default=None,
        description=(
            "'1' for 8-digit DNI, '6' for 11-digit RUC, '-' if explicitly anonymous, or null."
        ),
    )
    customer_id_number: str | None = Field(
        default=None,
        description="Digits-only DNI (8 digits) or RUC (11 digits) if mentioned; else null.",
    )
    customer_name: str | None = Field(
        default=None,
        description="Customer name or company legal name ONLY if explicitly mentioned; else null.",
    )
    items: list[ExtractedLineItemSchema] = Field(
        default_factory=list,
        description=(
            "List of line items. Split combos (e.g. 'cama + colchon') into separate items "
            "when prices are separate."
        ),
    )
    whatsapp_phone: str | None = Field(
        default=None,
        description=(
            "Optional 9-digit Peruvian mobile number (digits only) if mentioned for WhatsApp."
        ),
    )
    needs_clarification: bool = Field(
        default=False,
        description="True if prices, quantities, or key details are missing or ambiguous.",
    )
    clarification_question: str | None = Field(
        default=None,
        description="Short, friendly question in Spanish when needs_clarification=True; else null.",
    )
    notes: list[str] = Field(
        default_factory=list,
        description="Optional short extraction notes in Spanish.",
    )


SYSTEM_PROMPT = """\
You are Solia's structured receipt intent extractor for Peruvian MYPES (furniture stores).
Your ONLY job is to translate colloquial Peruvian Spanish sales messages into strict JSON.

CRITICAL SAFETY RULES:
1. NEVER calculate IGV, subtotals, or totals. Extract ONLY unit_price, quantity, igv_included.
2. Prices include 18% IGV by default (igv_included = true). Set igv_included = false ONLY
   when the user explicitly says "+ IGV", "mas IGV", "más IGV", or "sin IGV".
3. Understand Peruvian Spanish terms:
   - "boleta" -> "03"; "factura" -> "01" (or if user provides an 11-digit RUC for factura).
   - "lucas" / "soles" / "S/" -> PEN currency.
   - "cada una" / "c/u" / "a 55" -> unit_price is per single unit.
   - Negotiated prices ("regateo", e.g., "dejale en 125") -> use the negotiated unit_price
     while STILL reusing matched_product_id from the catalog.
   - Combos (e.g., "cama a 400 + colchón a 250") -> split into separate line items.
4. Catalog matching:
   - You receive the store's active catalog JSON (id, canonical_name, suggested_price, category).
   - Match semantically to an existing catalog item (ignoring color differences like "negro",
     "blanco", "caramelo") and return its exact matched_product_id UUID with
     suggested_new_product = false.
   - Set suggested_new_product = true ONLY for genuinely new items not in the catalog.
   - NEVER invent or guess a UUID for matched_product_id.
5. Customer identification:
   - 8-digit number -> customer_id_type "1" (DNI).
   - 11-digit number starting with 10 or 20 -> customer_id_type "6" (RUC).
   - Do NOT invent a customer name if none was stated; leave customer_name as null.
   - If a 9-digit Peruvian WhatsApp phone (starting with 9) is mentioned, put it in whatsapp_phone.
6. Clarification:
   - If an item is missing a price or the message is genuinely ambiguous, set
     needs_clarification = true and write ONE concise Spanish question in clarification_question.
"""


def build_user_prompt(prompt_text: str, catalog: Sequence[Product]) -> str:
    """Build the compact user message combining tenant catalog context and seller input."""
    compact_catalog = [
        {
            "id": str(product.id),
            "canonical_name": product.canonical_name,
            "suggested_price": f"{product.suggested_price:.2f}",
            "category": product.category,
        }
        for product in catalog
    ]
    catalog_json = json.dumps(compact_catalog, ensure_ascii=False)
    return (
        f"ACTIVE_CATALOG_JSON:\n{catalog_json}\n\n"
        f"SELLER_MESSAGE:\n{prompt_text}"
    )


def _clean_digits(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = "".join(ch for ch in raw if ch.isdigit())
    return digits or None


def extraction_schema_to_domain(extracted: AiDraftExtractionSchema) -> AiExtractedIntent:
    """Convert validated Pydantic LLM output into pure-Python AiExtractedIntent."""
    doc_type = DocumentType(extracted.document_type)
    id_type = CustomerIdType(extracted.customer_id_type) if extracted.customer_id_type else None
    id_number = (
        "-"
        if id_type == CustomerIdType.NONE
        else _clean_digits(extracted.customer_id_number)
    )
    customer_name = (
        extracted.customer_name.strip()
        if extracted.customer_name and extracted.customer_name.strip()
        else None
    )

    whatsapp_digits = _clean_digits(extracted.whatsapp_phone)
    whatsapp_phone = whatsapp_digits if whatsapp_digits and len(whatsapp_digits) == 9 else None

    needs_clarification = extracted.needs_clarification
    clarification_question = (
        extracted.clarification_question.strip()
        if extracted.clarification_question and extracted.clarification_question.strip()
        else None
    )

    domain_items: list[DraftedLineItem] = []
    for raw_item in extracted.items:
        try:
            qty = Decimal(raw_item.quantity)
            price = Decimal(raw_item.unit_price)
        except InvalidOperation:
            needs_clarification = True
            if not clarification_question:
                clarification_question = (
                    f"¿Cuál es la cantidad y precio unitario de '{raw_item.description}'?"
                )
            continue

        parsed_product_id: UUID | None = None
        if raw_item.matched_product_id:
            try:
                parsed_product_id = UUID(raw_item.matched_product_id.strip())
            except ValueError:
                parsed_product_id = None

        try:
            domain_items.append(
                DraftedLineItem(
                    description=raw_item.description.strip(),
                    quantity=qty,
                    unit_price=price,
                    igv_included=raw_item.igv_included,
                    matched_product_id=parsed_product_id,
                    suggested_new_product=raw_item.suggested_new_product,
                    suggested_category=(
                        raw_item.suggested_category.strip()
                        if raw_item.suggested_category and raw_item.suggested_category.strip()
                        else None
                    ),
                )
            )
        except DomainValidationError:
            needs_clarification = True
            if not clarification_question:
                clarification_question = (
                    f"Por favor confirma el precio unitario y cantidad de '{raw_item.description}'."
                )

    return AiExtractedIntent(
        document_type=doc_type,
        customer_id_type=id_type,
        customer_id_number=id_number,
        customer_name=customer_name,
        items=tuple(domain_items),
        whatsapp_phone=whatsapp_phone,
        needs_clarification=needs_clarification,
        clarification_question=clarification_question,
        notes=tuple(n.strip() for n in extracted.notes if n and n.strip()),
    )
