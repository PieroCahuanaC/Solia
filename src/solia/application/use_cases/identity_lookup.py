"""Use case for local-cache-first Peruvian DNI/RUC identity lookup with graceful fallback."""

from uuid import UUID

from solia.application.ports.identity import IdentityLookupPort, IdentityLookupResult
from solia.application.ports.persistence import ReceiptRepositoryPort
from solia.domain.exceptions import DomainValidationError
from solia.domain.models import CustomerIdType


def _validate_id(id_type: CustomerIdType, id_number: str) -> str:
    clean = id_number.strip()
    if id_type == CustomerIdType.DNI:
        if len(clean) != 8 or not clean.isascii() or not clean.isdigit():
            raise DomainValidationError("DNI must be exactly 8 numeric digits.")
        return clean
    if id_type == CustomerIdType.RUC:
        if len(clean) != 11 or not clean.isascii() or not clean.isdigit():
            raise DomainValidationError("RUC must be exactly 11 numeric digits.")
        return clean
    raise DomainValidationError("Identity lookup only supports DNI ('1') or RUC ('6').")


class LookupCustomerIdentityUseCase:
    """Resolve Peruvian DNI/RUC via tenant PostgreSQL cache first, then external API."""

    def __init__(
        self,
        receipt_repo: ReceiptRepositoryPort,
        identity_port: IdentityLookupPort | None = None,
    ) -> None:
        self._receipt_repo = receipt_repo
        self._identity_port = identity_port

    def execute(
        self,
        company_id: UUID,
        id_type: CustomerIdType,
        id_number: str,
    ) -> IdentityLookupResult | None:
        """Look up customer legal name; return None gracefully when unavailable."""
        clean_number = _validate_id(id_type, id_number)

        cached_name = self._receipt_repo.find_latest_customer_name(
            company_id=company_id,
            id_type=id_type,
            id_number=clean_number,
        )
        if cached_name is not None:
            return IdentityLookupResult(
                id_type=id_type,
                id_number=clean_number,
                legal_name=cached_name,
                address=None,
                source="local_cache",
            )

        if self._identity_port is None:
            return None

        if id_type == CustomerIdType.DNI:
            return self._identity_port.lookup_dni(clean_number)
        return self._identity_port.lookup_ruc(clean_number)
