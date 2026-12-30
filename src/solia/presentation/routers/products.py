"""Optional per-RUC anti-duplicate product catalog routers (auth required)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from solia.domain.exceptions import ResourceNotFoundError
from solia.presentation.auth import AuthenticatedUser, get_current_user
from solia.presentation.dependencies import AppContainer, get_container
from solia.presentation.schemas import (
    CreateProductRequest,
    ProductResponse,
    UpdateProductRequest,
)

router = APIRouter(prefix="/api/v1/companies/{company_id}/products", tags=["Catalog"])


def _resolve_effective_catalog_company_id(container: AppContainer, company_id: UUID) -> UUID:
    company = container.company_repo.get_company_by_id(company_id)
    if company is None or not company.is_active:
        raise ResourceNotFoundError(f"Active company {company_id} not found.")
    return company.effective_catalog_company_id


@router.post(
    "",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_product(
    company_id: UUID,
    body: CreateProductRequest,
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ProductResponse:
    """Create a canonical product in the company's effective (own or delegated) catalog."""
    effective_company_id = _resolve_effective_catalog_company_id(container, company_id)
    product = container.catalog_uc.create_product(
        company_id=effective_company_id,
        canonical_name=body.canonical_name,
        suggested_price=body.suggested_price,
        category=body.category,
        min_price=body.min_price,
    )
    return ProductResponse.from_domain(product)


@router.get("", response_model=list[ProductResponse])
def list_or_search_products(
    company_id: UUID,
    q: str | None = Query(default=None, description="Case-insensitive substring search"),
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> list[ProductResponse]:
    """List or search active catalog products in the company's effective catalog."""
    effective_company_id = _resolve_effective_catalog_company_id(container, company_id)
    if q is not None and q.strip():
        products = container.catalog_uc.search_products(effective_company_id, q)
    else:
        products = container.catalog_uc.list_active_products(effective_company_id)
    return [ProductResponse.from_domain(p) for p in products]


@router.patch("/{product_id}", response_model=ProductResponse)
def update_product(
    company_id: UUID,
    product_id: UUID,
    body: UpdateProductRequest,
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> ProductResponse:
    """Update a canonical catalog product in the company's effective catalog."""
    effective_company_id = _resolve_effective_catalog_company_id(container, company_id)
    existing = container.product_repo.get_product_by_id(effective_company_id, product_id)
    if existing is None:
        raise ResourceNotFoundError(f"Product {product_id} not found for company {company_id}.")

    new_min_price = (
        None
        if body.clear_min_price
        else (body.min_price if body.min_price is not None else existing.min_price)
    )
    updated = container.catalog_uc.update_product(
        company_id=effective_company_id,
        product_id=product_id,
        canonical_name=(
            body.canonical_name if body.canonical_name is not None else existing.canonical_name
        ),
        suggested_price=(
            body.suggested_price if body.suggested_price is not None else existing.suggested_price
        ),
        category=body.category if body.category is not None else existing.category,
        min_price=new_min_price,
        is_active=body.is_active if body.is_active is not None else existing.is_active,
    )
    return ProductResponse.from_domain(updated)
