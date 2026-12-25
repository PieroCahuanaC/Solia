"""SUNAT SOAP sendBill gateway adapter built on zeep."""

import io
import zipfile
from pathlib import Path

import requests
from lxml import etree
from zeep import Client
from zeep.exceptions import Fault
from zeep.transports import Transport
from zeep.wsse.username import UsernameToken

from solia.application.ports.sunat import SunatResponse, SunatSubmissionOutcome

SUNAT_BETA_WSDL_URL = "https://e-beta.sunat.gob.pe/ol-ti-itcpfegem-beta/billService?wsdl"
_LOCAL_WSDL_PATH = Path(__file__).resolve().parent / "wsdl" / "billService.wsdl"
_BINDING_QNAME = "{http://service.sunat.gob.pe}BillServicePortBinding"
_CBC_NS = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"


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

    outcome = (
        SunatSubmissionOutcome.ACCEPTED if code == "0" else SunatSubmissionOutcome.REJECTED
    )
    return SunatResponse(
        outcome=outcome,
        code=code,
        description=description,
        notes=notes,
        cdr_xml_bytes=cdr_xml_bytes,
    )


class ZeepSunatGateway:
    """Direct SUNAT SOAP client implementing SunatGatewayPort via zeep."""

    def __init__(
        self,
        wsdl_url: str = SUNAT_BETA_WSDL_URL,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._wsdl_url = wsdl_url
        self._endpoint_url = wsdl_url.split("?", maxsplit=1)[0]
        self._timeout_seconds = timeout_seconds

    def send_bill(
        self,
        filename_base: str,
        signed_xml_bytes: bytes,
        ruc: str,
        sol_user: str,
        sol_password: str,
    ) -> SunatResponse:
        """Send a signed UBL 2.1 XML document to SUNAT sendBill and parse the CDR."""
        zip_bytes = _package_xml_as_zip(filename_base, signed_xml_bytes)
        zip_filename = f"{filename_base}.zip"

        session = requests.Session()
        transport = Transport(  # type: ignore[no-untyped-call]
            session=session,
            timeout=self._timeout_seconds,
            operation_timeout=self._timeout_seconds,
        )
        wsse = UsernameToken(f"{ruc}{sol_user}", sol_password)  # type: ignore[no-untyped-call]

        try:
            client = Client(  # type: ignore[no-untyped-call]
                wsdl=str(_LOCAL_WSDL_PATH),
                wsse=wsse,
                transport=transport,
            )
            service = client.create_service(_BINDING_QNAME, self._endpoint_url)  # type: ignore[no-untyped-call]
            cdr_zip_bytes = service.sendBill(
                fileName=zip_filename,
                contentFile=zip_bytes,
            )
        except Fault as exc:
            fault_code = str(exc.code) if exc.code is not None else None
            fault_message = str(exc.message) if exc.message else str(exc)
            return SunatResponse(
                outcome=SunatSubmissionOutcome.REJECTED,
                code=fault_code,
                description=fault_message,
            )
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            return SunatResponse(
                outcome=SunatSubmissionOutcome.TIMEOUT,
                code=None,
                description=str(exc),
            )

        if not isinstance(cdr_zip_bytes, bytes):
            raise RuntimeError(
                f"Expected bytes from SUNAT sendBill, received {type(cdr_zip_bytes).__name__}."
            )
        return _parse_cdr_zip(cdr_zip_bytes)
