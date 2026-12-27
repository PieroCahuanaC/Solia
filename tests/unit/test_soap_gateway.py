"""Unit tests for ZeepSunatGateway getStatusCdr parsing and error handling."""

import io
import zipfile
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests
from zeep.exceptions import Fault

from solia.application.ports.sunat import SunatSubmissionOutcome
from solia.infrastructure.sunat.soap_gateway import ZeepSunatGateway


def _build_cdr_zip(code: str, description: str, notes: tuple[str, ...] = ()) -> bytes:
    notes_xml = "".join(f"<cbc:Note>{note}</cbc:Note>" for note in notes)
    cdr_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ar:ApplicationResponse '
        'xmlns:ar="urn:oasis:names:specification:ubl:schema:xsd:ApplicationResponse-2" '
        'xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
        'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">'
        f"{notes_xml}"
        "<cac:DocumentResponse><cac:Response>"
        f"<cbc:ResponseCode>{code}</cbc:ResponseCode>"
        f"<cbc:Description>{description}</cbc:Description>"
        "</cac:Response></cac:DocumentResponse>"
        "</ar:ApplicationResponse>"
    ).encode()

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("R-20000000001-01-F001-1.xml", cdr_xml)
    return buffer.getvalue()


class TestZeepSunatGatewayGetStatusCdr:
    """Verify getStatusCdr parsing across CDR ZIP, not-found, SOAP Fault, and timeouts."""

    def test_get_status_cdr_parses_accepted_cdr_zip(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        cdr_zip = _build_cdr_zip(
            code="0",
            description="La Factura numero F001-1, ha sido aceptada",
            notes=("Observacion 1",),
        )
        fake_service = MagicMock()
        fake_service.getStatusCdr.return_value = SimpleNamespace(
            statusCode="0004",
            statusMessage="La constancia existe",
            content=cdr_zip,
        )

        gateway = ZeepSunatGateway()
        monkeypatch.setattr(gateway, "_create_service", lambda **kwargs: fake_service)

        result = gateway.get_status_cdr(
            ruc="20000000001",
            document_type="01",
            series="F001",
            correlative=1,
            sol_user="MODDATOS",
            sol_password="moddatos",
        )

        assert result.outcome == SunatSubmissionOutcome.ACCEPTED
        assert result.code == "0"
        assert result.description == "La Factura numero F001-1, ha sido aceptada"
        assert result.notes == ("Observacion 1",)
        assert result.cdr_xml_bytes is not None
        fake_service.getStatusCdr.assert_called_once_with(
            rucComprobante="20000000001",
            tipoComprobante="01",
            serieComprobante="F001",
            numeroComprobante=1,
        )

    def test_get_status_cdr_parses_rejected_cdr_zip(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        cdr_zip = _build_cdr_zip(code="2335", description="Firma invalida")
        fake_service = MagicMock()
        fake_service.getStatusCdr.return_value = SimpleNamespace(
            statusCode="0004",
            statusMessage="La constancia existe",
            content=cdr_zip,
        )

        gateway = ZeepSunatGateway()
        monkeypatch.setattr(gateway, "_create_service", lambda **kwargs: fake_service)

        result = gateway.get_status_cdr(
            ruc="20000000001",
            document_type="01",
            series="F001",
            correlative=1,
            sol_user="MODDATOS",
            sol_password="moddatos",
        )

        assert result.outcome == SunatSubmissionOutcome.REJECTED
        assert result.code == "2335"
        assert result.description == "Firma invalida"
        assert result.cdr_xml_bytes is not None

    def test_get_status_cdr_without_content_returns_rejected_with_status_code(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake_service = MagicMock()
        fake_service.getStatusCdr.return_value = SimpleNamespace(
            statusCode="0127",
            statusMessage="El ticket/comprobante no existe",
            content=None,
        )

        gateway = ZeepSunatGateway()
        monkeypatch.setattr(gateway, "_create_service", lambda **kwargs: fake_service)

        result = gateway.get_status_cdr(
            ruc="20000000001",
            document_type="01",
            series="F001",
            correlative=99,
            sol_user="MODDATOS",
            sol_password="moddatos",
        )

        assert result.outcome == SunatSubmissionOutcome.REJECTED
        assert result.code == "0127"
        assert result.description == "El ticket/comprobante no existe"
        assert result.cdr_xml_bytes is None

    def test_get_status_cdr_handles_soap_fault(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake_service = MagicMock()
        fake_service.getStatusCdr.side_effect = Fault(
            message="Error de autenticacion SOL",
            code="soap-env:Client.0109",
        )

        gateway = ZeepSunatGateway()
        monkeypatch.setattr(gateway, "_create_service", lambda **kwargs: fake_service)

        result = gateway.get_status_cdr(
            ruc="20000000001",
            document_type="01",
            series="F001",
            correlative=1,
            sol_user="BADUSER",
            sol_password="badpassword",
        )

        assert result.outcome == SunatSubmissionOutcome.REJECTED
        assert result.code == "soap-env:Client.0109"
        assert "autenticacion" in result.description

    @pytest.mark.parametrize(
        "exc",
        [
            requests.exceptions.ReadTimeout("Read timed out"),
            requests.exceptions.ConnectionError("Connection reset by peer"),
        ],
    )
    def test_get_status_cdr_handles_timeout_and_connection_error(
        self,
        monkeypatch: pytest.MonkeyPatch,
        exc: Exception,
    ) -> None:
        fake_service = MagicMock()
        fake_service.getStatusCdr.side_effect = exc

        gateway = ZeepSunatGateway()
        monkeypatch.setattr(gateway, "_create_service", lambda **kwargs: fake_service)

        result = gateway.get_status_cdr(
            ruc="20000000001",
            document_type="01",
            series="F001",
            correlative=1,
            sol_user="MODDATOS",
            sol_password="moddatos",
        )

        assert result.outcome == SunatSubmissionOutcome.TIMEOUT
        assert result.code is None
        assert result.cdr_xml_bytes is None
