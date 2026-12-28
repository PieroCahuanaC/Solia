"""Unit tests for local-cache-first DNI/RUC lookup and Decolecta HTTP adapter."""

from unittest.mock import MagicMock
from uuid import uuid4

import pytest
import requests

from solia.application.ports.identity import IdentityLookupResult
from solia.application.use_cases.identity_lookup import LookupCustomerIdentityUseCase
from solia.domain import CustomerIdType, DomainValidationError
from solia.infrastructure.identity import DecolectaIdentityLookup


class TestLookupCustomerIdentityUseCase:
    """Verify local DB cache priority, external fallback, and validation errors."""

    def test_local_cache_hit_skips_external_api(self) -> None:
        fake_repo = MagicMock()
        fake_repo.find_latest_customer_name.return_value = "JUAN PÉREZ GARCÍA"
        fake_port = MagicMock()

        use_case = LookupCustomerIdentityUseCase(fake_repo, fake_port)
        result = use_case.execute(uuid4(), CustomerIdType.DNI, "45678912")

        assert result is not None
        assert result.source == "local_cache"
        assert result.legal_name == "JUAN PÉREZ GARCÍA"
        fake_port.lookup_dni.assert_not_called()

    def test_cache_miss_delegates_to_external_port(self) -> None:
        fake_repo = MagicMock()
        fake_repo.find_latest_customer_name.return_value = None
        fake_port = MagicMock()
        fake_port.lookup_ruc.return_value = IdentityLookupResult(
            id_type=CustomerIdType.RUC,
            id_number="20601234567",
            legal_name="HYCA S.A.C.",
            address="AV. EL SOL 1450",
            source="external_api",
        )

        use_case = LookupCustomerIdentityUseCase(fake_repo, fake_port)
        result = use_case.execute(uuid4(), CustomerIdType.RUC, "20601234567")

        assert result is not None
        assert result.source == "external_api"
        assert result.legal_name == "HYCA S.A.C."
        fake_port.lookup_ruc.assert_called_once_with("20601234567")

    @pytest.mark.parametrize(
        ("id_type", "bad_number"),
        [
            (CustomerIdType.DNI, "1234"),
            (CustomerIdType.RUC, "20601234"),
            (CustomerIdType.NONE, "-"),
        ],
    )
    def test_invalid_id_raises_domain_validation_error(
        self,
        id_type: CustomerIdType,
        bad_number: str,
    ) -> None:
        use_case = LookupCustomerIdentityUseCase(MagicMock(), None)
        with pytest.raises(DomainValidationError):
            use_case.execute(uuid4(), id_type, bad_number)


class TestDecolectaIdentityLookup:
    """Verify Decolecta DNI/RUC response shape parsing and graceful failure fallback."""

    def test_missing_token_returns_none_without_http_call(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        mock_get = MagicMock()
        monkeypatch.setattr(requests, "get", mock_get)

        adapter = DecolectaIdentityLookup(token=None)

        assert adapter.lookup_dni("45678912") is None
        assert adapter.lookup_ruc("20601234567") is None
        mock_get.assert_not_called()

    @pytest.mark.parametrize(
        ("payload", "expected_name"),
        [
            ({"full_name": "MARÍA LÓPEZ QUISPE"}, "MARÍA LÓPEZ QUISPE"),
            (
                {
                    "nombres": "JUAN CARLOS",
                    "apellidoPaterno": "PÉREZ",
                    "apellidoMaterno": "GARCÍA",
                },
                "JUAN CARLOS PÉREZ GARCÍA",
            ),
            (
                {
                    "first_name": "ANA",
                    "first_last_name": "TORRES",
                    "second_last_name": "SILVA",
                },
                "ANA TORRES SILVA",
            ),
        ],
    )
    def test_lookup_dni_parses_common_response_shapes(
        self,
        monkeypatch: pytest.MonkeyPatch,
        payload: dict[str, str],
        expected_name: str,
    ) -> None:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = payload
        monkeypatch.setattr(requests, "get", MagicMock(return_value=mock_resp))

        adapter = DecolectaIdentityLookup(token="decolecta-token")
        result = adapter.lookup_dni("45678912")

        assert result is not None
        assert result.legal_name == expected_name
        assert result.source == "external_api"

    def test_lookup_ruc_parses_razon_social_and_direccion(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "razon_social": "INVERSIONES DEL SUR S.A.C.",
            "direccion": "AV. LARCO 456",
        }
        monkeypatch.setattr(requests, "get", MagicMock(return_value=mock_resp))

        adapter = DecolectaIdentityLookup(token="decolecta-token")
        result = adapter.lookup_ruc("20601234567")

        assert result is not None
        assert result.legal_name == "INVERSIONES DEL SUR S.A.C."
        assert result.address == "AV. LARCO 456"

    def test_http_errors_and_timeouts_return_none_gracefully(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        mock_401 = MagicMock(status_code=401)
        monkeypatch.setattr(requests, "get", MagicMock(return_value=mock_401))
        adapter = DecolectaIdentityLookup(token="bad-token")
        assert adapter.lookup_dni("45678912") is None

        monkeypatch.setattr(
            requests,
            "get",
            MagicMock(side_effect=requests.exceptions.Timeout("Timed out")),
        )
        assert adapter.lookup_ruc("20601234567") is None
