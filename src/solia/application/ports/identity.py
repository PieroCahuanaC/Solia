"""Hexagonal port for Peruvian DNI (RENIEC) and RUC (SUNAT) identity lookup."""

from dataclasses import dataclass
from typing import Protocol

from solia.domain.models import CustomerIdType


@dataclass(frozen=True)
class IdentityLookupResult:
    """Resolved taxpayer or citizen identity from local cache or external API."""

    id_type: CustomerIdType
    id_number: str
    legal_name: str
    address: str | None = None
    source: str = "external_api"


class IdentityLookupPort(Protocol):
    """Port for external Peruvian DNI and RUC identity lookups (e.g., Decolecta)."""

    def lookup_dni(self, dni: str) -> IdentityLookupResult | None:
        """Resolve an 8-digit Peruvian DNI; return None gracefully on miss or error."""
        ...

    def lookup_ruc(self, ruc: str) -> IdentityLookupResult | None:
        """Resolve an 11-digit Peruvian RUC; return None gracefully on miss or error."""
        ...
