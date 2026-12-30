"""HITL AI drafting and Peruvian DNI/RUC identity lookup routers (auth required)."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from solia.domain.exceptions import ResourceNotFoundError
from solia.domain.models import CustomerIdType
from solia.presentation.auth import AuthenticatedUser, get_current_user
from solia.presentation.dependencies import AppContainer, get_container
from solia.presentation.rate_limit import (
    enforce_draft_rate_limit,
    enforce_identity_rate_limit,
)
from solia.presentation.schemas import (
    DraftFromTextRequest,
    DraftReceiptResponse,
    IdentityLookupResponse,
)

router = APIRouter(prefix="/api/v1/companies/{company_id}", tags=["Assistant"])


@router.post("/draft-from-text", response_model=DraftReceiptResponse)
def draft_receipt_from_text(
    company_id: UUID,
    body: DraftFromTextRequest,
    _user: AuthenticatedUser = Depends(get_current_user),
    _rate_limit: None = Depends(enforce_draft_rate_limit),
    container: AppContainer = Depends(get_container),
) -> DraftReceiptResponse:
    """Extract a deterministic editable receipt draft from Spanish text (HITL only, no SUNAT)."""
    if container.draft_from_text_uc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI drafting provider is not configured. Set GEMINI_API_KEY or GROQ_API_KEY.",
        )
    preview = container.draft_from_text_uc.execute(
        company_id=company_id,
        prompt_text=body.text,
    )
    return DraftReceiptResponse.from_domain(preview)


@router.get("/identity/{id_type}/{id_number}", response_model=IdentityLookupResponse)
def lookup_customer_identity(
    company_id: UUID,
    id_type: CustomerIdType,
    id_number: str,
    _user: AuthenticatedUser = Depends(get_current_user),
    _rate_limit: None = Depends(enforce_identity_rate_limit),
    container: AppContainer = Depends(get_container),
) -> IdentityLookupResponse:
    """Resolve Peruvian DNI ('1') or RUC ('6') via local cache first, then external API."""
    company = container.company_repo.get_company_by_id(company_id)
    if company is None or not company.is_active:
        raise ResourceNotFoundError(f"Active company {company_id} not found.")

    result = container.identity_lookup_uc.execute(
        company_id=company_id,
        id_type=id_type,
        id_number=id_number,
    )
    if result is None:
        return IdentityLookupResponse(
            found=False,
            id_type=id_type,
            id_number=id_number.strip(),
            legal_name=None,
            address=None,
            source=None,
        )

    return IdentityLookupResponse(
        found=True,
        id_type=result.id_type,
        id_number=result.id_number,
        legal_name=result.legal_name,
        address=result.address,
        source=result.source,
    )
