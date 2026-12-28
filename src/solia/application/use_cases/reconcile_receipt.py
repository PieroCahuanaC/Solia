"""Use case reconciling PENDING_VERIFICATION receipts via SUNAT getStatusCdr (UC-04)."""

from dataclasses import dataclass, replace

from solia.application.ports.sunat import SunatGatewayPort, SunatSubmissionOutcome
from solia.domain.exceptions import InvalidStateTransitionError
from solia.domain.models import Receipt
from solia.domain.state_machine import ReceiptStatus, transition_status


@dataclass(frozen=True)
class ReconcileReceiptResult:
    """Output artifact of executing the ReconcileReceiptUseCase."""

    receipt: Receipt
    cdr_xml_bytes: bytes | None = None


class ReconcileReceiptUseCase:
    """Reconcile a receipt stuck in PENDING_VERIFICATION using SUNAT getStatusCdr."""

    def __init__(self, sunat_gateway: SunatGatewayPort) -> None:
        self._sunat_gateway = sunat_gateway

    def execute(
        self,
        receipt: Receipt,
        sol_user: str,
        sol_password: str,
        sunat_env: str = "beta",
    ) -> ReconcileReceiptResult:
        """Query SUNAT for the CDR status of a PENDING_VERIFICATION receipt.

        Transitions:
            - PENDING_VERIFICATION -> ACCEPTED (when SUNAT confirms accepted CDR)
            - PENDING_VERIFICATION -> REJECTED (when SUNAT reports rejection or not found)
            - PENDING_VERIFICATION -> PENDING_VERIFICATION (when reconciliation query times out)
        """
        if receipt.status != ReceiptStatus.PENDING_VERIFICATION:
            raise InvalidStateTransitionError(
                "Only PENDING_VERIFICATION receipts can be reconciled; "
                f"current status is {receipt.status.value}."
            )

        response = self._sunat_gateway.get_status_cdr(
            ruc=receipt.company.ruc,
            document_type=receipt.document_type.value,
            series=receipt.series,
            correlative=receipt.correlative,
            sol_user=sol_user,
            sol_password=sol_password,
            sunat_env=sunat_env,
        )

        if response.outcome == SunatSubmissionOutcome.TIMEOUT:
            updated_receipt = replace(
                receipt,
                sunat_description=response.description,
            )
            return ReconcileReceiptResult(receipt=updated_receipt, cdr_xml_bytes=None)

        target_status = (
            ReceiptStatus.ACCEPTED
            if response.outcome == SunatSubmissionOutcome.ACCEPTED
            else ReceiptStatus.REJECTED
        )
        final_status = transition_status(receipt.status, target_status)
        updated_receipt = replace(
            receipt,
            status=final_status,
            sunat_code=response.code,
            sunat_description=response.description,
            sunat_notes=response.notes,
        )
        return ReconcileReceiptResult(
            receipt=updated_receipt,
            cdr_xml_bytes=response.cdr_xml_bytes,
        )
