"""Hexagonal port definitions and DTOs for SUNAT UBL rendering, signing, and transmission."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from solia.domain.models import Receipt


@dataclass(frozen=True)
class SignedXmlResult:
    """Output of digitally signing a UBL 2.1 XML document."""

    xml_bytes: bytes
    digest_value: str


class SunatSubmissionOutcome(StrEnum):
    """Normalized transport/business outcome returned by the SUNAT SOAP gateway."""

    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    TIMEOUT = "TIMEOUT"


@dataclass(frozen=True)
class SunatResponse:
    """Structured result from a SUNAT sendBill or getStatusCdr call."""

    outcome: SunatSubmissionOutcome
    code: str | None
    description: str
    notes: tuple[str, ...] = ()
    cdr_xml_bytes: bytes | None = None


class XmlRendererPort(Protocol):
    """Port for rendering a domain Receipt into unsigned UBL 2.1 XML."""

    def render(self, receipt: Receipt) -> str:
        """Render a Factura (01), Boleta (03), or Credit Note (07) into UBL 2.1 XML text."""
        ...


class XmlSignerPort(Protocol):
    """Port for applying an enveloped XMLDSig digital signature to UBL 2.1 XML."""

    def sign(self, xml_str: str, pfx_bytes: bytes, pfx_password: str) -> SignedXmlResult:
        """Sign the XML document using the tenant's PKCS#12 certificate."""
        ...


class SunatGatewayPort(Protocol):
    """Port for transmitting receipts and reconciling CDR status with SUNAT via SOAP."""

    def send_bill(
        self,
        filename_base: str,
        signed_xml_bytes: bytes,
        ruc: str,
        sol_user: str,
        sol_password: str,
        sunat_env: str = "beta",
    ) -> SunatResponse:
        """Package and transmit a signed XML receipt to SUNAT and parse its CDR response."""
        ...

    def get_status_cdr(
        self,
        ruc: str,
        document_type: str,
        series: str,
        correlative: int,
        sol_user: str,
        sol_password: str,
        sunat_env: str = "beta",
    ) -> SunatResponse:
        """Query SUNAT getStatusCdr to recover a CDR for a receipt stuck in timeout."""
        ...
