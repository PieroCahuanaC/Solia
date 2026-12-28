"""Peruvian DNI/RUC external identity lookup adapters."""

from solia.infrastructure.identity.decolecta_lookup import (
    DEFAULT_DECOLECTA_BASE_URL,
    DecolectaIdentityLookup,
)

__all__ = ["DEFAULT_DECOLECTA_BASE_URL", "DecolectaIdentityLookup"]
