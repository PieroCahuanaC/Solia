"""Use cases for managing the optional per-RUC anti-duplicate product catalog."""

from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID, uuid4

from solia.application.ports.persistence import ProductRepositoryPort
from solia.domain.catalog import PriceWarning, Product, evaluate_sale_price


class ProductCatalogUseCase:
    """Create, update, search, and evaluate soft min_price guardrails on per-RUC products."""

    def __init__(self, product_repo: ProductRepositoryPort) -> None:
        self._product_repo = product_repo

    def create_product(
        self,
        company_id: UUID,
        canonical_name: str,
        suggested_price: Decimal,
        category: str | None = None,
        min_price: Decimal | None = None,
    ) -> Product:
        """Validate and persist a new canonical product for a tenant company."""
        product = Product(
            id=uuid4(),
            company_id=company_id,
            canonical_name=canonical_name.strip(),
            category=category.strip() if category is not None else None,
            suggested_price=suggested_price,
            min_price=min_price,
            is_active=True,
        )
        return self._product_repo.create_product(product)

    def update_product(
        self,
        company_id: UUID,
        product_id: UUID,
        canonical_name: str,
        suggested_price: Decimal,
        category: str | None = None,
        min_price: Decimal | None = None,
        is_active: bool = True,
    ) -> Product:
        """Validate and update an existing canonical catalog product."""
        updated = Product(
            id=product_id,
            company_id=company_id,
            canonical_name=canonical_name.strip(),
            category=category.strip() if category is not None else None,
            suggested_price=suggested_price,
            min_price=min_price,
            is_active=is_active,
        )
        return self._product_repo.update_product(updated)

    def list_active_products(self, company_id: UUID) -> list[Product]:
        """List all active catalog items for ``company_id``."""
        return self._product_repo.list_active_products(company_id)

    def search_products(self, company_id: UUID, query: str) -> list[Product]:
        """Search active catalog items for ``company_id`` by case-insensitive substring."""
        return self._product_repo.search_products(company_id, query)

    def check_item_prices(
        self,
        company_id: UUID,
        items: Sequence[tuple[UUID, Decimal]],
    ) -> list[PriceWarning]:
        """Return non-blocking soft PriceWarnings for any linked item sold below min_price."""
        warnings: list[PriceWarning] = []
        for product_id, offered_price in items:
            product = self._product_repo.get_product_by_id(company_id, product_id)
            if product is None:
                continue
            warning = evaluate_sale_price(product, offered_price)
            if warning is not None:
                warnings.append(warning)
        return warnings
