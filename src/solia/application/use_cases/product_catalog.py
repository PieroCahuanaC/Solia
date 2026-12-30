"""Use cases for managing the optional per-RUC (or shared delegated) product catalog."""

from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID, uuid4

from solia.application.ports.persistence import CompanyRepositoryPort, ProductRepositoryPort
from solia.domain.catalog import PriceWarning, Product, evaluate_sale_price
from solia.domain.exceptions import ResourceNotFoundError
from solia.domain.text import normalize_upper


class ProductCatalogUseCase:
    """Create, update, search, and evaluate soft min_price guardrails on tenant catalogs."""

    def __init__(
        self,
        product_repo: ProductRepositoryPort,
        company_repo: CompanyRepositoryPort | None = None,
    ) -> None:
        self._product_repo = product_repo
        self._company_repo = company_repo

    def resolve_catalog_company_id(self, company_id: UUID) -> UUID:
        """Resolve a company's effective catalog owner (delegated catalog_company_id or self)."""
        if self._company_repo is None:
            return company_id
        company = self._company_repo.get_company_by_id(company_id)
        if company is None or not company.is_active:
            raise ResourceNotFoundError(f"Active company {company_id} not found.")
        return company.effective_catalog_company_id

    def get_product_by_id(self, company_id: UUID, product_id: UUID) -> Product | None:
        """Fetch a catalog product scoped to ``company_id``'s effective catalog."""
        effective_company_id = self.resolve_catalog_company_id(company_id)
        return self._product_repo.get_product_by_id(effective_company_id, product_id)

    def create_product(
        self,
        company_id: UUID,
        canonical_name: str,
        suggested_price: Decimal,
        category: str | None = None,
        min_price: Decimal | None = None,
    ) -> Product:
        """Validate and persist a new canonical product in the company's effective catalog."""
        effective_company_id = self.resolve_catalog_company_id(company_id)
        product = Product(
            id=uuid4(),
            company_id=effective_company_id,
            canonical_name=normalize_upper(canonical_name),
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
        """Validate and update an existing canonical product in the effective catalog."""
        effective_company_id = self.resolve_catalog_company_id(company_id)
        updated = Product(
            id=product_id,
            company_id=effective_company_id,
            canonical_name=normalize_upper(canonical_name),
            category=category.strip() if category is not None else None,
            suggested_price=suggested_price,
            min_price=min_price,
            is_active=is_active,
        )
        return self._product_repo.update_product(updated)

    def list_active_products(self, company_id: UUID) -> list[Product]:
        """List all active catalog items for ``company_id``'s effective catalog."""
        effective_company_id = self.resolve_catalog_company_id(company_id)
        return self._product_repo.list_active_products(effective_company_id)

    def search_products(self, company_id: UUID, query: str) -> list[Product]:
        """Search active catalog items for ``company_id``'s effective catalog."""
        effective_company_id = self.resolve_catalog_company_id(company_id)
        return self._product_repo.search_products(effective_company_id, query)

    def check_item_prices(
        self,
        company_id: UUID,
        items: Sequence[tuple[UUID, Decimal]],
    ) -> list[PriceWarning]:
        """Return non-blocking soft PriceWarnings for any linked item sold below min_price."""
        effective_company_id = self.resolve_catalog_company_id(company_id)
        warnings: list[PriceWarning] = []
        for product_id, offered_price in items:
            product = self._product_repo.get_product_by_id(effective_company_id, product_id)
            if product is None:
                continue
            warning = evaluate_sale_price(product, offered_price)
            if warning is not None:
                warnings.append(warning)
        return warnings
