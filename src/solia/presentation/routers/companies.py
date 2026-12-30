"""Multi-RUC company registration and document series routers (auth required)."""

import base64
import binascii
from uuid import UUID

from fastapi import APIRouter, Depends, status

from solia.domain.exceptions import DomainValidationError, ResourceNotFoundError
from solia.domain.models import CompanyProfile
from solia.presentation.auth import AuthenticatedUser, get_current_user
from solia.presentation.dependencies import AppContainer, get_container
from solia.presentation.schemas import (
    CompanyResponse,
    RegisterCompanyRequest,
    RegisterCompanyResponse,
    SeriesResponse,
)

router = APIRouter(prefix="/api/v1/companies", tags=["Companies"])


@router.post(
    "",
    response_model=RegisterCompanyResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_company(
    body: RegisterCompanyRequest,
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> RegisterCompanyResponse:
    """Register a multi-RUC tenant, encrypting .pfx and SOL secrets at rest."""
    try:
        pfx_bytes = base64.b64decode(body.pfx_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise DomainValidationError("pfx_base64 must be valid base64-encoded binary data.") from exc

    if not pfx_bytes:
        raise DomainValidationError("Decoded pfx_base64 payload must not be empty.")

    profile = CompanyProfile(
        ruc=body.ruc,
        legal_name=body.legal_name,
        trade_name=body.trade_name,
        ubigeo=body.ubigeo,
        address=body.address,
        department=body.department,
        province=body.province,
        district=body.district,
        address_type_code=body.address_type_code,
    )
    result = container.company_uc.register_company(
        profile=profile,
        sol_user=body.sol_user,
        sol_password=body.sol_password,
        pfx_bytes=pfx_bytes,
        pfx_password=body.pfx_password,
        sunat_env=body.sunat_env,
        catalog_company_id=body.catalog_company_id,
    )
    return RegisterCompanyResponse(
        company=CompanyResponse.from_record(result.company),
        series=[SeriesResponse.from_record(s) for s in result.series],
    )


@router.get("", response_model=list[CompanyResponse])
def list_companies(
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> list[CompanyResponse]:
    """List all active multi-RUC companies (secrets strictly excluded)."""
    companies = container.company_uc.list_active_companies()
    return [CompanyResponse.from_record(c) for c in companies]


@router.get("/{company_id}/series", response_model=list[SeriesResponse])
def list_company_series(
    company_id: UUID,
    _user: AuthenticatedUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> list[SeriesResponse]:
    """List configured document series and current correlatives for a company."""
    company = container.company_repo.get_company_by_id(company_id)
    if company is None or not company.is_active:
        raise ResourceNotFoundError(f"Active company {company_id} not found.")
    series = container.company_repo.list_series(company_id)
    return [SeriesResponse.from_record(s) for s in series]
