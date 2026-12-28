"""SUNAT SOAP sendBill and getStatusCdr gateway adapter built on zeep."""

import io
import re
import time
import zipfile
from pathlib import Path
from typing import Any

import requests
from lxml import etree
from zeep import Client
from zeep.exceptions import Fault
from zeep.transports import Transport
from zeep.wsse.username import UsernameToken

from solia.application.ports.sunat import SunatResponse, SunatSubmissionOutcome
from solia.infrastructure.logging import log_sunat_event

SUNAT_BETA_SEND_URL = "https://e-beta.sunat.gob.pe/ol-ti-itcpfegem-beta/billService"
SUNAT_PROD_SEND_URL = "https://e-factura.sunat.gob.pe/ol-ti-itcpfegem/billService"
SUNAT_BETA_CONSULT_URL = "https://e-beta.sunat.gob.pe/ol-ti-itcpfegem-beta/billService"
SUNAT_PROD_CONSULT_URL = "https://e-factura.sunat.gob.pe/ol-it-wsconscpegem/billConsultService"

# Backward-compatible WSDL URL constants
SUNAT_BETA_WSDL_URL = f"{SUNAT_BETA_SEND_URL}?wsdl"
SUNAT_CONSULT_WSDL_URL = f"{SUNAT_PROD_CONSULT_URL}?wsdl"

_WSDL_DIR = Path(__file__).resolve().parent / "wsdl"
_BILL_SERVICE_WSDL_PATH = _WSDL_DIR / "billService.wsdl"
_BILL_CONSULT_WSDL_PATH = _WSDL_DIR / "billConsultService.wsdl"
_BILL_BINDING_QNAME = "{http://service.sunat.gob.pe}BillServicePortBinding"
_CONSULT_BINDING_QNAME = "{http://service.sunat.gob.pe}BillConsultServicePortBinding"
_CBC_NS = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
_NUMERIC_CODE_RE = re.compile(r"(\d+)$")


def _strip_wsdl_query(url: str) -> str:
    return url.strip().split("?", maxsplit=1)[0]


def _extract_numeric_code(raw_code: str | None) -> int | None:
    """Extract the trailing numeric SUNAT code from values like '0', '4027', or 'Client.0130'."""
    if not raw_code or not raw_code.strip():
        return None
    cleaned = raw_code.strip()
    if cleaned.isdigit():
        return int(cleaned)
    match = _NUMERIC_CODE_RE.search(cleaned)
    return int(match.group(1)) if match else None


def _classify_cdr_response_code(code: str) -> SunatSubmissionOutcome:
    """Classify SUNAT CDR ResponseCode according to SEE del Contribuyente rules.

    - 0: ACCEPTED cleanly
    - >= 4000 (4000-4999): ACCEPTED with observations
    - 0100-1999: TIMEOUT (maps to PENDING_VERIFICATION, eligible for getStatusCdr)
    - 2000-3999 (or unrecognized): REJECTED (non-retryable business/schema error)
    """
    numeric = _extract_numeric_code(code)
    if numeric is None:
        return SunatSubmissionOutcome.REJECTED
    if numeric == 0 or numeric >= 4000:
        return SunatSubmissionOutcome.ACCEPTED
    if 100 <= numeric <= 1999:
        return SunatSubmissionOutcome.TIMEOUT
    return SunatSubmissionOutcome.REJECTED


def _classify_send_bill_fault_code(code: str | None) -> SunatSubmissionOutcome:
    """Classify SUNAT sendBill SOAP Fault codes (0100-1999 -> PENDING_VERIFICATION)."""
    numeric = _extract_numeric_code(code)
    if numeric is not None and 100 <= numeric <= 1999:
        return SunatSubmissionOutcome.TIMEOUT
    return SunatSubmissionOutcome.REJECTED


def _format_observation_description(code: str, description: str, notes: tuple[str, ...]) -> str:
    """Preserve observation code and <cbc:Note> messages cleanly inside sunat_description."""
    parts: list[str] = []
    if description:
        parts.append(description)
    if notes:
        joined_notes = "; ".join(notes)
        if joined_notes not in description:
            parts.append(f"Observaciones: {joined_notes}")
    combined = " | ".join(parts) if parts else f"Aceptado con observación {code}"
    if code not in combined:
        return f"[Obs {code}] {combined}"
    return combined


def _package_xml_as_zip(filename_base: str, signed_xml_bytes: bytes) -> bytes:
    """Package signed XML bytes into an in-memory ZIP archive expected by SUNAT."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{filename_base}.xml", signed_xml_bytes)
    return buffer.getvalue()


def _parse_cdr_zip(cdr_zip_bytes: bytes) -> SunatResponse:
    """Extract and parse SUNAT's ApplicationResponse CDR XML from the returned ZIP."""
    with zipfile.ZipFile(io.BytesIO(cdr_zip_bytes), mode="r") as zf:
        xml_names = [name for name in zf.namelist() if name.lower().endswith(".xml")]
        if not xml_names:
            raise RuntimeError("SUNAT CDR ZIP archive did not contain an XML document.")
        cdr_xml_bytes = zf.read(xml_names[0])

    cdr_root = etree.fromstring(cdr_xml_bytes)
    code_el = cdr_root.find(f".//{{{_CBC_NS}}}ResponseCode")
    desc_el = cdr_root.find(f".//{{{_CBC_NS}}}Description")
    note_els = cdr_root.findall(f".//{{{_CBC_NS}}}Note")

    code = code_el.text.strip() if code_el is not None and code_el.text else ""
    description = desc_el.text.strip() if desc_el is not None and desc_el.text else ""
    notes = tuple(el.text.strip() for el in note_els if el.text and el.text.strip())

    outcome = _classify_cdr_response_code(code)
    numeric = _extract_numeric_code(code)
    if outcome == SunatSubmissionOutcome.ACCEPTED and numeric is not None and numeric >= 4000:
        description = _format_observation_description(code, description, notes)

    return SunatResponse(
        outcome=outcome,
        code=code,
        description=description,
        notes=notes,
        cdr_xml_bytes=cdr_xml_bytes,
    )


def _parse_status_cdr_response(status_cdr: Any) -> SunatResponse:
    """Normalize SUNAT getStatusCdr statusResponse object into a SunatResponse."""
    if status_cdr is None:
        return SunatResponse(
            outcome=SunatSubmissionOutcome.REJECTED,
            code=None,
            description="Empty statusCdr response from SUNAT.",
        )

    content = getattr(status_cdr, "content", None)
    if isinstance(content, bytes) and len(content) > 0:
        return _parse_cdr_zip(content)

    raw_code = getattr(status_cdr, "statusCode", None)
    raw_message = getattr(status_cdr, "statusMessage", None)
    code = str(raw_code).strip() if raw_code is not None and str(raw_code).strip() else None
    description = (
        str(raw_message).strip()
        if raw_message is not None and str(raw_message).strip()
        else "CDR not available from SUNAT."
    )
    return SunatResponse(
        outcome=SunatSubmissionOutcome.REJECTED,
        code=code,
        description=description,
    )


class ZeepSunatGateway:
    """Direct SUNAT SOAP client implementing SunatGatewayPort via zeep and bundled local WSDLs."""

    def __init__(
        self,
        wsdl_url: str = SUNAT_BETA_WSDL_URL,
        consult_wsdl_url: str = SUNAT_CONSULT_WSDL_URL,
        *,
        prod_send_url: str = SUNAT_PROD_SEND_URL,
        prod_consult_url: str = SUNAT_PROD_CONSULT_URL,
        beta_consult_url: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        # Beta endpoints may be overridden for testing, while Prod endpoints remain strictly
        # isolated so a global Beta default can NEVER leak into a Prod company.
        self._beta_send_endpoint_url = _strip_wsdl_query(wsdl_url)
        self._prod_send_endpoint_url = _strip_wsdl_query(prod_send_url)
        self._beta_consult_endpoint_url = _strip_wsdl_query(
            beta_consult_url if beta_consult_url is not None else consult_wsdl_url
        )
        self._prod_consult_endpoint_url = _strip_wsdl_query(prod_consult_url)
        self._timeout_seconds = timeout_seconds

    def resolve_send_endpoint(self, sunat_env: str) -> str:
        """Select the exact SUNAT sendBill SOAP endpoint from a company's sunat_env."""
        normalized = sunat_env.strip().lower()
        if normalized == "prod":
            return self._prod_send_endpoint_url
        if normalized == "beta":
            return self._beta_send_endpoint_url
        raise ValueError(f"Unsupported sunat_env: {sunat_env!r}. Expected 'beta' or 'prod'.")

    def resolve_consult_endpoint(self, sunat_env: str) -> str:
        """Select the exact SUNAT getStatusCdr SOAP endpoint from a company's sunat_env."""
        normalized = sunat_env.strip().lower()
        if normalized == "prod":
            return self._prod_consult_endpoint_url
        if normalized == "beta":
            return self._beta_consult_endpoint_url
        raise ValueError(f"Unsupported sunat_env: {sunat_env!r}. Expected 'beta' or 'prod'.")

    def _create_service(
        self,
        local_wsdl_path: Path,
        binding_qname: str,
        endpoint_url: str,
        ruc: str,
        sol_user: str,
        sol_password: str,
    ) -> Any:
        """Build a configured zeep service proxy backed strictly by a bundled local WSDL."""
        session = requests.Session()
        transport = Transport(  # type: ignore[no-untyped-call]
            session=session,
            timeout=self._timeout_seconds,
            operation_timeout=self._timeout_seconds,
        )
        wsse = UsernameToken(f"{ruc}{sol_user}", sol_password)  # type: ignore[no-untyped-call]
        client = Client(  # type: ignore[no-untyped-call]
            wsdl=str(local_wsdl_path),
            wsse=wsse,
            transport=transport,
        )
        return client.create_service(binding_qname, endpoint_url)  # type: ignore[no-untyped-call]

    def send_bill(
        self,
        filename_base: str,
        signed_xml_bytes: bytes,
        ruc: str,
        sol_user: str,
        sol_password: str,
        sunat_env: str = "beta",
    ) -> SunatResponse:
        """Send a signed UBL 2.1 XML document to SUNAT sendBill and parse the CDR."""
        started = time.monotonic()
        endpoint_url = self.resolve_send_endpoint(sunat_env)
        zip_bytes = _package_xml_as_zip(filename_base, signed_xml_bytes)
        zip_filename = f"{filename_base}.zip"

        response: SunatResponse
        try:
            service = self._create_service(
                local_wsdl_path=_BILL_SERVICE_WSDL_PATH,
                binding_qname=_BILL_BINDING_QNAME,
                endpoint_url=endpoint_url,
                ruc=ruc,
                sol_user=sol_user,
                sol_password=sol_password,
            )
            cdr_zip_bytes = service.sendBill(
                fileName=zip_filename,
                contentFile=zip_bytes,
            )
        except Fault as exc:
            fault_code = str(exc.code) if exc.code is not None else None
            fault_message = str(exc.message) if exc.message else str(exc)
            response = SunatResponse(
                outcome=_classify_send_bill_fault_code(fault_code),
                code=fault_code,
                description=fault_message,
            )
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            response = SunatResponse(
                outcome=SunatSubmissionOutcome.TIMEOUT,
                code=None,
                description=str(exc),
            )
        else:
            if not isinstance(cdr_zip_bytes, bytes):
                raise RuntimeError(
                    f"Expected bytes from SUNAT sendBill, received {type(cdr_zip_bytes).__name__}."
                )
            response = _parse_cdr_zip(cdr_zip_bytes)

        log_sunat_event(
            operation="sendBill",
            sunat_env=sunat_env.strip().lower(),
            ruc=ruc,
            document=filename_base,
            outcome=response.outcome.value,
            sunat_code=response.code,
            duration_ms=(time.monotonic() - started) * 1000.0,
        )
        return response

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
        """Query SUNAT billConsultService getStatusCdr to reconcile a timed-out receipt."""
        started = time.monotonic()
        endpoint_url = self.resolve_consult_endpoint(sunat_env)
        document_ref = f"{ruc}-{document_type}-{series}-{correlative}"

        response: SunatResponse
        try:
            service = self._create_service(
                local_wsdl_path=_BILL_CONSULT_WSDL_PATH,
                binding_qname=_CONSULT_BINDING_QNAME,
                endpoint_url=endpoint_url,
                ruc=ruc,
                sol_user=sol_user,
                sol_password=sol_password,
            )
            status_cdr = service.getStatusCdr(
                rucComprobante=ruc,
                tipoComprobante=document_type,
                serieComprobante=series,
                numeroComprobante=correlative,
            )
        except Fault as exc:
            fault_code = str(exc.code) if exc.code is not None else None
            fault_message = str(exc.message) if exc.message else str(exc)
            response = SunatResponse(
                outcome=SunatSubmissionOutcome.REJECTED,
                code=fault_code,
                description=fault_message,
            )
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            response = SunatResponse(
                outcome=SunatSubmissionOutcome.TIMEOUT,
                code=None,
                description=str(exc),
            )
        else:
            response = _parse_status_cdr_response(status_cdr)

        log_sunat_event(
            operation="getStatusCdr",
            sunat_env=sunat_env.strip().lower(),
            ruc=ruc,
            document=document_ref,
            outcome=response.outcome.value,
            sunat_code=response.code,
            duration_ms=(time.monotonic() - started) * 1000.0,
        )
        return response
