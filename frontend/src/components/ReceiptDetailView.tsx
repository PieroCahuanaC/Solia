import { ArrowLeft, Code2, RefreshCw } from "lucide-react";
import { useState } from "react";

import { type SoliaApiClient, triggerBlobDownload } from "../lib/api";
import { toUserFriendlyErrorMessage } from "../lib/errors";
import { formatDecimalString, formatPeruvianDate } from "../lib/money";
import type { Receipt } from "../types/api";
import { ShareActions } from "./ShareActions";

interface ReceiptDetailViewProps {
  api: SoliaApiClient;
  receipt: Receipt;
  onBack: () => void;
  onReceiptUpdated: (updated: Receipt) => void;
  onCreditNoteCreated: (creditNote: Receipt, originalId: string) => void;
}

function docTypeLabel(type: Receipt["document_type"]): string {
  if (type === "01") return "FACTURA";
  if (type === "07") return "NOTA DE CRÉDITO";
  return "BOLETA";
}

export function ReceiptDetailView({
  api,
  receipt,
  onBack,
  onReceiptUpdated,
  onCreditNoteCreated,
}: ReceiptDetailViewProps) {
  const [showVoidForm, setShowVoidForm] = useState(false);
  const [voidReason, setVoidReason] = useState("ANULACION DE LA OPERACION");
  const [busy, setBusy] = useState<"void" | "reconcile" | "xml" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleDownloadXml() {
    setError(null);
    setBusy("xml");
    try {
      const blob = await api.downloadReceiptXml(receipt.id);
      triggerBlobDownload(blob, `${receipt.sunat_filename}.xml`, false);
    } catch (err) {
      setError(toUserFriendlyErrorMessage(err, "read", "No se pudo descargar el XML."));
    } finally {
      setBusy(null);
    }
  }

  async function handleReconcile() {
    setError(null);
    setBusy("reconcile");
    try {
      const updated = await api.reconcileReceipt(receipt.id);
      onReceiptUpdated(updated);
    } catch (err) {
      setError(toUserFriendlyErrorMessage(err, "write", "No se pudo verificar en SUNAT."));
    } finally {
      setBusy(null);
    }
  }

  async function handleConfirmVoid() {
    const cleanReason = voidReason.trim();
    if (!cleanReason) {
      setError("Ingresa el motivo de anulación.");
      return;
    }
    setError(null);
    setBusy("void");
    try {
      const creditNote = await api.voidReceipt(receipt.id, cleanReason);
      setShowVoidForm(false);
      onCreditNoteCreated(creditNote, receipt.id);
    } catch (err) {
      setError(toUserFriendlyErrorMessage(err, "emit", "No se pudo anular el comprobante."));
    } finally {
      setBusy(null);
    }
  }

  const isCreditNote = receipt.document_type === "07";
  const canVoid =
    receipt.status === "ACCEPTED" && !receipt.is_voided && !isCreditNote;

  return (
    <div className="space-y-4">
      <button
        type="button"
        onClick={onBack}
        className="flex items-center gap-1.5 text-sm font-medium text-[#525252] hover:text-[#111111]"
      >
        <ArrowLeft className="h-4 w-4" />
        <span>Historial</span>
      </button>

      {/* Summary card */}
      <div className="rounded-2xl border border-[#E5E5E5] bg-white p-5">
        <div className="flex items-start justify-between gap-3">
          <div>
            {isCreditNote ? (
              <span className="inline-block rounded-md border border-rose-200 bg-rose-50 px-2 py-0.5 text-xs font-semibold uppercase tracking-wide text-rose-700">
                {docTypeLabel(receipt.document_type)}
              </span>
            ) : (
              <p className="text-xs font-medium uppercase tracking-wide text-[#666666]">
                {docTypeLabel(receipt.document_type)}
              </p>
            )}
            <h1 className="mt-0.5 text-xl font-semibold text-[#111111] tabular-nums">
              {receipt.document_number}
            </h1>
            <p className="mt-1 text-xs text-[#666666] tabular-nums">
              {formatPeruvianDate(receipt.issue_date)} · {receipt.issue_time.slice(0, 5)}
            </p>
          </div>

          {receipt.status === "PENDING_VERIFICATION" && (
            <span className="rounded-md bg-[#FEF3C7] px-2.5 py-1 text-xs font-medium text-[#92400E]">
              Pendiente
            </span>
          )}
          {receipt.status === "REJECTED" && (
            <span className="rounded-md bg-[#FEE2E2] px-2.5 py-1 text-xs font-medium text-[#991B1B]">
              Rechazado
            </span>
          )}
          {receipt.is_voided && (
            <span className="rounded-md bg-[#EDEDEA] px-2.5 py-1 text-xs font-medium text-[#525252]">
              Anulado
            </span>
          )}
        </div>

        <div className="mt-4 border-t border-[#E5E5E5] pt-3 text-sm">
          <p className="font-medium text-[#111111]">{receipt.customer.legal_name}</p>
          <p className="text-xs text-[#666666] tabular-nums">
            {receipt.customer.id_type === "6"
              ? `RUC ${receipt.customer.id_number}`
              : receipt.customer.id_type === "1"
                ? `DNI ${receipt.customer.id_number}`
                : "Sin documento"}
          </p>
          {receipt.reference_document_number && (
            <p className="mt-1 text-xs text-[#525252]">
              Modifica: {receipt.reference_document_number}
            </p>
          )}
        </div>

        {/* Items breakdown */}
        <div className="mt-4 divide-y divide-[#F0F0EC] border-t border-[#E5E5E5] pt-2">
          {receipt.items.map((item, idx) => (
            <div key={idx} className="flex items-start justify-between gap-3 py-2 text-sm">
              <div className="min-w-0 flex-1">
                <p className="text-[#111111]">{item.description}</p>
                <p className="text-xs text-[#666666] tabular-nums">
                  {item.quantity} × S/ {formatDecimalString(item.unit_price_incl_igv)}
                </p>
              </div>
              <span className="shrink-0 font-medium text-[#111111] tabular-nums">
                S/ {formatDecimalString(item.line_total_amount)}
              </span>
            </div>
          ))}
        </div>

        {/* Totals */}
        <div className="mt-3 space-y-1 border-t border-[#E5E5E5] pt-3 text-sm">
          <div className="flex justify-between text-[#525252]">
            <span>Op. gravada</span>
            <span className="tabular-nums">S/ {formatDecimalString(receipt.op_gravada)}</span>
          </div>
          <div className="flex justify-between text-[#525252]">
            <span>IGV (18%)</span>
            <span className="tabular-nums">S/ {formatDecimalString(receipt.total_igv)}</span>
          </div>
          <div
            className={`flex justify-between pt-1 text-base font-semibold ${
              isCreditNote ? "text-rose-600" : "text-[#111111]"
            }`}
          >
            <span>Total</span>
            <span className="tabular-nums">
              {isCreditNote
                ? `-S/ ${formatDecimalString(receipt.payable_total)}`
                : `S/ ${formatDecimalString(receipt.payable_total)}`}
            </span>
          </div>
        </div>

        {receipt.sunat_description && (
          <p className="mt-3 border-t border-[#E5E5E5] pt-3 text-xs text-[#666666]">
            {receipt.sunat_description}
          </p>
        )}
      </div>

      {/* Primary actions */}
      {receipt.status === "ACCEPTED" && <ShareActions api={api} receipt={receipt} />}

      {receipt.status === "PENDING_VERIFICATION" && (
        <button
          type="button"
          onClick={handleReconcile}
          disabled={busy !== null}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#111111] px-4 py-3 text-sm font-medium text-white hover:opacity-90 disabled:opacity-40"
        >
          <RefreshCw className="h-4 w-4" />
          <span>{busy === "reconcile" ? "Verificando..." : "Verificar en SUNAT"}</span>
        </button>
      )}

      {/* Secondary artifact & inline void actions */}
      <div className="space-y-2.5">
        <button
          type="button"
          onClick={handleDownloadXml}
          disabled={busy !== null}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-[#E5E5E5] bg-white px-4 py-2.5 text-sm font-medium text-[#111111] hover:bg-[#F2F2EE] disabled:opacity-40"
        >
          <Code2 className="h-4 w-4" />
          <span>{busy === "xml" ? "Descargando..." : "Descargar XML"}</span>
        </button>

        {canVoid && !showVoidForm && (
          <button
            type="button"
            onClick={() => setShowVoidForm(true)}
            className="w-full rounded-xl border border-[#E5E5E5] bg-white px-4 py-2.5 text-sm font-medium text-[#B42318] hover:border-[#B42318]"
          >
            Anular
          </button>
        )}

        {canVoid && showVoidForm && (
          <div className="rounded-xl border border-[#E5E5E5] bg-white p-4 space-y-3">
            <label htmlFor="void-reason" className="block text-xs font-medium text-[#111111]">
              Motivo de anulación (Nota de crédito)
            </label>
            <input
              id="void-reason"
              type="text"
              value={voidReason}
              onChange={(e) => setVoidReason(e.target.value)}
              className="w-full rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-3 py-2 text-sm outline-none focus:border-[#111111] focus:bg-white"
            />
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setShowVoidForm(false)}
                className="flex-1 rounded-lg border border-[#E5E5E5] bg-white px-3 py-2 text-sm font-medium text-[#525252]"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={handleConfirmVoid}
                disabled={busy !== null}
                className="flex-1 rounded-lg bg-[#B42318] px-3 py-2 text-sm font-medium text-white disabled:opacity-40"
              >
                {busy === "void" ? "Anulando..." : "Confirmar anulación"}
              </button>
            </div>
          </div>
        )}
      </div>

      {error && (
        <p role="alert" className="text-sm text-[#B42318]">
          {error}
        </p>
      )}
    </div>
  );
}
