"""Decolecta Peruvian RENIEC (DNI) and SUNAT (RUC) identity lookup adapter."""

from typing import Any

import requests

from solia.application.ports.identity import IdentityLookupResult
from solia.domain.models import CustomerIdType

DEFAULT_DECOLECTA_BASE_URL = "https://api.decolecta.com/v1"


def _extract_dni_name(data: dict[str, Any]) -> str | None:
    """Parse full person name across common Peruvian RENIEC/Decolecta response shapes."""
    full_name = data.get("full_name") or data.get("nombre_completo") or data.get("nombre")
    if isinstance(full_name, str) and full_name.strip():
        return full_name.strip()

    spanish_parts = [
        data.get("nombres"),
        data.get("apellidoPaterno") or data.get("apellido_paterno"),
        data.get("apellidoMaterno") or data.get("apellido_materno"),
    ]
    joined_es = " ".join(str(p).strip() for p in spanish_parts if isinstance(p, str) and p.strip())
    if joined_es:
        return joined_es

    english_parts = [
        data.get("first_name"),
        data.get("first_last_name"),
        data.get("second_last_name"),
    ]
    joined_en = " ".join(str(p).strip() for p in english_parts if isinstance(p, str) and p.strip())
    return joined_en or None


def _extract_ruc_info(data: dict[str, Any]) -> tuple[str | None, str | None]:
    """Parse company legal name and optional address across Peruvian SUNAT/Decolecta shapes."""
    name = (
        data.get("razon_social")
        or data.get("razonSocial")
        or data.get("nombre")
        or data.get("legal_name")
    )
    legal_name = name.strip() if isinstance(name, str) and name.strip() else None

    raw_address = data.get("direccion") or data.get("address")
    address = (
        raw_address.strip()
        if isinstance(raw_address, str) and raw_address.strip() and raw_address.strip() != "-"
        else None
    )
    return legal_name, address


class DecolectaIdentityLookup:
    """HTTP adapter for Peruvian DNI/RUC lookup via Decolecta with graceful fallback."""

    def __init__(
        self,
        token: str | None,
        base_url: str = DEFAULT_DECOLECTA_BASE_URL,
        timeout_seconds: float = 4.0,
    ) -> None:
        self._token = token.strip() if token and token.strip() else None
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds

    def _get_json(self, path: str, params: dict[str, str]) -> dict[str, Any] | None:
        if self._token is None:
            return None
        url = f"{self._base_url}{path}"
        try:
            response = requests.get(
                url,
                params=params,
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Accept": "application/json",
                },
                timeout=self._timeout_seconds,
            )
            if response.status_code != 200:
                return None
            payload = response.json()
        except (requests.RequestException, ValueError):
            return None

        return payload if isinstance(payload, dict) else None

    def lookup_dni(self, dni: str) -> IdentityLookupResult | None:
        """Query Decolecta RENIEC DNI endpoint; return None gracefully on error or miss."""
        data = self._get_json("/reniec/dni", {"numero": dni.strip()})
        if data is None:
            return None
        legal_name = _extract_dni_name(data)
        if not legal_name:
            return None
        return IdentityLookupResult(
            id_type=CustomerIdType.DNI,
            id_number=dni.strip(),
            legal_name=legal_name,
            address=None,
            source="external_api",
        )

    def lookup_ruc(self, ruc: str) -> IdentityLookupResult | None:
        """Query Decolecta SUNAT RUC endpoint; return None gracefully on error or miss."""
        data = self._get_json("/sunat/ruc", {"numero": ruc.strip()})
        if data is None:
            return None
        legal_name, address = _extract_ruc_info(data)
        if not legal_name:
            return None
        return IdentityLookupResult(
            id_type=CustomerIdType.RUC,
            id_number=ruc.strip(),
            legal_name=legal_name,
            address=address,
            source="external_api",
        )
