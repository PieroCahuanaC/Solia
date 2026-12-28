"""Use case orchestrating UBL 2.1 rendering, XMLDSig signing, and SUNAT submission."""

from dataclasses import dataclass, replace

from solia.application.ports.sunat import (
    SunatGatewayPort,
    SunatSubmissionOutcome,
    XmlRendererPort,
    XmlSignerPort,
)
from solia.domain.exceptions import InvalidStateTransitionError
from solia.domain.models import Receipt
from solia.domain.state_machine import ReceiptStatus, transition_status

_OUTCOME_TO_STATUS: dict[SunatSubmissionOutcome, ReceiptStatus] = {
    SunatSubmissionOutcome.ACCEPTED: ReceiptStatus.ACCEPTED,
    SunatSubmissionOutcome.REJECTED: ReceiptStatus.REJECTED,
    SunatSubmissionOutcome.TIMEOUT: ReceiptStatus.PENDING_VERIFICATION,
}


@dataclass(frozen=True)
class IssueReceiptResult:
    """Output artifact of executing the IssueReceiptUseCase."""

    receipt: Receipt
    signed_xml_bytes: bytes
    cdr_xml_bytes: bytes | None = None


class IssueReceiptUseCase:
    """Orchestrate direct SUNAT receipt issuance with strict state-machine transitions."""

    def __init__(
        self,
        xml_renderer: XmlRendererPort,
        xml_signer: XmlSignerPort,
        sunat_gateway: SunatGatewayPort,
    ) -> None:
        self._xml_renderer = xml_renderer
        self._xml_signer = xml_signer
        self._sunat_gateway = sunat_gateway

    def execute(
        self,
        receipt: Receipt,
        pfx_bytes: bytes,
        pfx_password: str,
        sol_user: str,
        sol_password: str,
        sunat_env: str = "beta",
    ) -> IssueReceiptResult:
        """Issue a confirmed DRAFT receipt directly to SUNAT.

        Transitions:
            DRAFT -> SIGNING -> SENDING -> ACCEPTED | REJECTED | PENDING_VERIFICATION
        """
        if receipt.status != ReceiptStatus.DRAFT:
            raise InvalidStateTransitionError(
                f"Only DRAFT receipts can be issued; current status is {receipt.status.value}."
            )

        signing_status = transition_status(receipt.status, ReceiptStatus.SIGNING)
        signing_receipt = replace(receipt, status=signing_status)

        xml_str = self._xml_renderer.render(signing_receipt)
        signed = self._xml_signer.sign(xml_str, pfx_bytes, pfx_password)

        sending_status = transition_status(signing_receipt.status, ReceiptStatus.SENDING)
        sending_receipt = replace(
            signing_receipt,
            status=sending_status,
            digest_value=signed.digest_value,
        )

        sunat_response = self._sunat_gateway.send_bill(
            filename_base=sending_receipt.sunat_filename,
            signed_xml_bytes=signed.xml_bytes,
            ruc=sending_receipt.company.ruc,
            sol_user=sol_user,
            sol_password=sol_password,
            sunat_env=sunat_env,
        )

        target_status = _OUTCOME_TO_STATUS[sunat_response.outcome]
        final_status = transition_status(sending_receipt.status, target_status)
        final_receipt = replace(
            sending_receipt,
            status=final_status,
            sunat_code=sunat_response.code,
            sunat_description=sunat_response.description,
            sunat_notes=sunat_response.notes,
        )

        return IssueReceiptResult(
            receipt=final_receipt,
            signed_xml_bytes=signed.xml_bytes,
            cdr_xml_bytes=sunat_response.cdr_xml_bytes,
        )
