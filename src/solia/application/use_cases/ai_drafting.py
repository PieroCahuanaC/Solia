"""HITL use case converting natural language text into a deterministic editable draft."""

from dataclasses import replace
from uuid import UUID

from solia.application.ports.ai import AiDraftingPort
from solia.application.ports.persistence import (
    CompanyRepositoryPort,
    ProductRepositoryPort,
)
from solia.application.use_cases.identity_lookup import LookupCustomerIdentityUseCase
from solia.domain.catalog import PriceWarning, evaluate_sale_price
from solia.domain.drafting import (
    DraftedCustomer,
    DraftedLineItem,
    ReceiptDraftPreview,
    build_draft_preview,
)
from solia.domain.exceptions import DomainValidationError, ResourceNotFoundError
from solia.domain.models import CustomerIdType, DocumentType
from solia.domain.text import fold_diacritics, normalize_upper


def _is_digits(value: str, length: int) -> bool:
    return len(value) == length and value.isascii() and value.isdigit()


class DraftReceiptFromTextUseCase:
    """Orchestrate AI intent extraction, catalog guardrails, identity lookup, and Decimal math.

    HITL Guarantee:
        This use case NEVER writes to ``receipts``, NEVER allocates a correlative number,
        and NEVER triggers a SUNAT SOAP submission.
    """

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        product_repo: ProductRepositoryPort,
        ai_drafter: AiDraftingPort,
        identity_lookup_uc: LookupCustomerIdentityUseCase,
    ) -> None:
        self._company_repo = company_repo
        self._product_repo = product_repo
        self._ai_drafter = ai_drafter
        self._identity_lookup_uc = identity_lookup_uc

    def execute(self, company_id: UUID, prompt_text: str) -> ReceiptDraftPreview:
        """Convert free-text Peruvian Spanish prompt into a deterministic ReceiptDraftPreview."""
        clean_prompt = prompt_text.strip()
        if not clean_prompt:
            raise DomainValidationError("prompt text must be a non-empty string.")

        company = self._company_repo.get_company_by_id(company_id)
        if company is None or not company.is_active:
            raise ResourceNotFoundError(f"Active company {company_id} not found.")

        catalog = self._product_repo.list_active_products(company.effective_catalog_company_id)
        catalog_by_id = {product.id: product for product in catalog}
        catalog_by_folded_name = {
            fold_diacritics(product.canonical_name): product for product in catalog
        }

        raw_intent = self._ai_drafter.extract_draft(clean_prompt, catalog)

        # Validate matched_product_id against actual tenant catalog (protect against hallucinated
        # or cross-tenant UUIDs), apply diacritic-insensitive name fallback, normalize descriptions
        # to uppercase, and compute non-blocking soft min_price warnings.
        sanitized_items: list[DraftedLineItem] = []
        price_warnings: list[PriceWarning] = []
        for item in raw_intent.items:
            matched_product = None
            if item.matched_product_id is not None:
                matched_product = catalog_by_id.get(item.matched_product_id)
            else:
                folded_desc = fold_diacritics(item.description)
                matched_product = catalog_by_folded_name.get(folded_desc)
                if matched_product is None and folded_desc:
                    candidates = [
                        prod
                        for folded_name, prod in catalog_by_folded_name.items()
                        if folded_desc in folded_name
                    ]
                    if len(candidates) == 1:
                        matched_product = candidates[0]

            if matched_product is not None:
                warning = evaluate_sale_price(matched_product, item.unit_price)
                if warning is not None:
                    price_warnings.append(warning)
                sanitized_items.append(
                    replace(
                        item,
                        description=normalize_upper(matched_product.canonical_name),
                        matched_product_id=matched_product.id,
                        suggested_new_product=False,
                    )
                )
            else:
                sanitized_items.append(
                    replace(
                        item,
                        description=normalize_upper(item.description),
                        matched_product_id=None,
                    )
                )

        normalized_intent_name = (
            normalize_upper(raw_intent.customer_name)
            if raw_intent.customer_name and raw_intent.customer_name.strip()
            else raw_intent.customer_name
        )
        sanitized_intent = replace(
            raw_intent,
            customer_name=normalized_intent_name,
            items=tuple(sanitized_items),
        )

        # Suggest first active series matching document type (fallback to F001 / B001).
        series_list = self._company_repo.list_series(company_id)
        matching_series = [
            s.series
            for s in series_list
            if s.is_active and s.document_type == sanitized_intent.document_type
        ]
        default_series = (
            "F001" if sanitized_intent.document_type == DocumentType.FACTURA else "B001"
        )
        suggested_series = matching_series[0] if matching_series else default_series

        # Auto-enrich customer name via local cache -> Decolecta when DNI/RUC is present
        resolved_customer = self._resolve_customer(
            company_id=company_id,
            id_type=sanitized_intent.customer_id_type,
            id_number=sanitized_intent.customer_id_number,
            customer_name=sanitized_intent.customer_name,
        )

        return build_draft_preview(
            intent=sanitized_intent,
            suggested_series=suggested_series,
            resolved_customer=resolved_customer,
            price_warnings=price_warnings,
        )

    def _resolve_customer(
        self,
        company_id: UUID,
        id_type: CustomerIdType | None,
        id_number: str | None,
        customer_name: str | None,
    ) -> DraftedCustomer | None:
        clean_number = (id_number or "").strip()
        clean_name = normalize_upper(customer_name) if customer_name else ""

        inferred_type = id_type
        if inferred_type is None and clean_number:
            if _is_digits(clean_number, 11):
                inferred_type = CustomerIdType.RUC
            elif _is_digits(clean_number, 8):
                inferred_type = CustomerIdType.DNI

        if inferred_type == CustomerIdType.RUC and _is_digits(clean_number, 11):
            if clean_name:
                return DraftedCustomer(
                    id_type=CustomerIdType.RUC,
                    id_number=clean_number,
                    legal_name=clean_name,
                    lookup_source="user_input",
                )
            lookup = self._identity_lookup_uc.execute(company_id, CustomerIdType.RUC, clean_number)
            if lookup is not None:
                return DraftedCustomer(
                    id_type=CustomerIdType.RUC,
                    id_number=clean_number,
                    legal_name=normalize_upper(lookup.legal_name),
                    lookup_source=lookup.source,
                )
            return DraftedCustomer(
                id_type=CustomerIdType.RUC,
                id_number=clean_number,
                legal_name="",
                lookup_source="manual_required",
            )

        if inferred_type == CustomerIdType.DNI and _is_digits(clean_number, 8):
            if clean_name:
                return DraftedCustomer(
                    id_type=CustomerIdType.DNI,
                    id_number=clean_number,
                    legal_name=clean_name,
                    lookup_source="user_input",
                )
            lookup = self._identity_lookup_uc.execute(company_id, CustomerIdType.DNI, clean_number)
            if lookup is not None:
                return DraftedCustomer(
                    id_type=CustomerIdType.DNI,
                    id_number=clean_number,
                    legal_name=normalize_upper(lookup.legal_name),
                    lookup_source=lookup.source,
                )
            return DraftedCustomer(
                id_type=CustomerIdType.DNI,
                id_number=clean_number,
                legal_name="",
                lookup_source="manual_required",
            )

        return None
