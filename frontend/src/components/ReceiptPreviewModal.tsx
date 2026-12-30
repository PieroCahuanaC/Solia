import { Loader2, X } from "lucide-react";
import { useEffect } from "react";

import { formatCents, formatDecimalString, type PreviewTotals } from "../lib/money";
import { toUpperSpanish } from "../lib/text";
import type { Company, CustomerIdType } from "../types/api";

export interface PreviewLineSummary {
  description: string;
  quantity: string;
  unitPrice: string;
  igvIncluded: boolean;
  subtotalCents: number;
}

export interface ReceiptPreviewData {
  documentType: "01" | "03";
  series: string;
  issueDateLabel: string;
  customer: {
    idType: CustomerIdType;
    idNumber: string;
    legalName: string;
  };
  items: PreviewLineSummary[];
  totals: PreviewTotals;
}

interface ReceiptPreviewModalProps {
  isOpen: boolean;
  company: Company;
  preview: ReceiptPreviewData | null;
  emitting: boolean;
  error: string | null;
  onConfirm: () => void;
  onCancel: () => void;
}

const HYCA_RUC = "20613538918";
const PIERO_RUC = "20616686128";

function getCompanyBadgeStyles(ruc: string): { container: string; dot: string } {
  if (ruc === HYCA_RUC) {
    return {
      container: "border-emerald-300 bg-emerald-50 text-emerald-900",
      dot: "bg-emerald-600",
    };
  }
  if (ruc === PIERO_RUC) {
    return {
      container: "border-orange-300 bg-orange-50 text-orange-900",
      dot: "bg-orange-600",
    };
  }
  return {
    container: "border-slate-300 bg-slate-50 text-slate-900",
    dot: "bg-slate-500",
  };
}

function formatCustomerDocument(idType: CustomerIdType, idNumber: string): string {
  if (idType === "6") return `RUC ${idNumber}`;
  if (idType === "1") return `DNI ${idNumber}`;
  return "Sin documento (-)";
}

/** Instant HTML/CSS receipt preview & confirmation modal shown before calling POST /receipts. */
export function ReceiptPreviewModal({
  isOpen,
  company,
  preview,
  emitting,
  error,
  onConfirm,
  onCancel,
}: ReceiptPreviewModalProps) {
  useEffect(() => {
    if (!isOpen) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !emitting) {
        onCancel();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, emitting, onCancel]);

  if (!isOpen || !preview) {
    return null;
  }

  const isFactura = preview.documentType === "01";
  const headerTheme = isFactura ? "bg-purple-700 text-white" : "bg-blue-600 text-white";
  const confirmButtonTheme = isFactura
    ? "bg-purple-700 text-white hover:bg-purple-800"
    : "bg-blue-600 text-white hover:bg-blue-700";
  const totalTextTheme = isFactura ? "text-purple-900" : "text-blue-900";
  const companyBadge = getCompanyBadgeStyles(company.ruc);

  const tradeName = toUpperSpanish(company.trade_name || company.legal_name);
  const legalName = toUpperSpanish(company.legal_name);
  const showSeparateLegalName = legalName.length > 0 && legalName !== tradeName;

  const docOfficialTitle = isFactura
    ? "FACTURA ELECTRÓNICA"
    : "BOLETA DE VENTA ELECTRÓNICA";
  const confirmQuestion = isFactura
    ? "¿Estás seguro de emitir esta FACTURA?"
    : "¿Estás seguro de emitir esta BOLETA?";

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="receipt-preview-title"
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 sm:items-center sm:p-4"
      onClick={(event) => {
        if (event.target === event.currentTarget && !emitting) {
          onCancel();
        }
      }}
    >
      <div className="flex max-h-[90vh] w-full max-w-lg flex-col overflow-hidden rounded-t-2xl bg-white shadow-xl sm:rounded-2xl">
        {/* Colored confirmation header */}
        <div className={`px-4 py-4 sm:px-5 ${headerTheme}`}>
          <div className="flex items-start justify-between gap-3">
            <div className="space-y-1">
              <p className="text-[11px] font-bold uppercase tracking-wider text-white/85">
                VISTA PREVIA · AÚN NO EMITIDO
              </p>
              <h2 id="receipt-preview-title" className="text-base font-bold leading-snug sm:text-lg">
                {confirmQuestion}
              </h2>
            </div>
            <button
              type="button"
              onClick={onCancel}
              disabled={emitting}
              aria-label="Cerrar vista previa"
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-white/85 transition-colors hover:bg-white/15 hover:text-white disabled:opacity-40"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Scrollable receipt preview body */}
        <div className="flex-1 space-y-3.5 overflow-y-auto p-4 sm:p-5">
          <div className="space-y-3.5 rounded-xl border border-[#E5E5E5] bg-[#FAFAF8] p-4">
            {/* Issuer block with company color badge */}
            <div className="flex flex-col gap-2 border-b border-dashed border-[#D4D4D4] pb-3">
              <div
                className={`inline-flex w-fit max-w-full items-center gap-2 rounded-lg border px-2.5 py-1 text-xs font-bold ${companyBadge.container}`}
              >
                <span
                  aria-hidden="true"
                  className={`h-2.5 w-2.5 shrink-0 rounded-full ${companyBadge.dot}`}
                />
                <span className="truncate">{tradeName}</span>
              </div>
              <div className="space-y-0.5 text-xs text-[#525252]">
                {showSeparateLegalName && (
                  <p className="font-medium text-[#262626]">{legalName}</p>
                )}
                <p className="font-semibold tabular-nums text-[#111111]">RUC: {company.ruc}</p>
              </div>
            </div>

            {/* Document type, series, and date */}
            <div className="flex flex-wrap items-start justify-between gap-2 border-b border-dashed border-[#D4D4D4] pb-3">
              <div>
                <p className="text-xs font-extrabold tracking-wide text-[#111111]">
                  {docOfficialTitle}
                </p>
                <p className="mt-0.5 text-xs text-[#525252]">
                  Serie <span className="font-bold text-[#111111]">{preview.series}</span> ·
                  Correlativo al emitir
                </p>
              </div>
              <div className="text-right text-xs text-[#525252]">
                <p className="text-[11px] uppercase text-[#737373]">Fecha</p>
                <p className="font-semibold tabular-nums text-[#111111]">
                  {preview.issueDateLabel}
                </p>
              </div>
            </div>

            {/* Customer block */}
            <div className="border-b border-dashed border-[#D4D4D4] pb-3 text-xs">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-[#737373]">
                Cliente
              </p>
              <p className="mt-0.5 break-words text-sm font-bold text-[#111111]">
                {preview.customer.legalName}
              </p>
              <p className="mt-0.5 tabular-nums text-[#525252]">
                {formatCustomerDocument(preview.customer.idType, preview.customer.idNumber)}
              </p>
            </div>

            {/* Items list */}
            <div className="space-y-2 border-b border-dashed border-[#D4D4D4] pb-3">
              <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wide text-[#737373]">
                <span>Detalle ({preview.items.length})</span>
                <span>Subtotal</span>
              </div>
              <div className="divide-y divide-[#EAEAE5]">
                {preview.items.map((item, idx) => (
                  <div key={idx} className="flex items-start justify-between gap-3 py-2 first:pt-0 last:pb-0">
                    <div className="min-w-0 flex-1">
                      <p className="break-words text-xs font-semibold leading-snug text-[#111111]">
                        {item.description}
                      </p>
                      <p className="mt-0.5 text-[11px] tabular-nums text-[#666666]">
                        {item.quantity} × S/ {formatDecimalString(item.unitPrice)}
                        {!item.igvIncluded ? " (+ IGV)" : ""}
                      </p>
                    </div>
                    <span className="shrink-0 text-xs font-bold tabular-nums text-[#111111]">
                      S/ {formatCents(item.subtotalCents)}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            {/* Totals summary */}
            <div className="space-y-1 text-xs">
              <div className="flex justify-between text-[#525252]">
                <span>Op. gravada</span>
                <span className="tabular-nums">
                  S/ {formatCents(preview.totals.opGravadaCents)}
                </span>
              </div>
              <div className="flex justify-between text-[#525252]">
                <span>IGV (18%)</span>
                <span className="tabular-nums">S/ {formatCents(preview.totals.igvCents)}</span>
              </div>
              <div
                className={`flex justify-between border-t border-[#E5E5E5] pt-2 text-base font-extrabold ${totalTextTheme}`}
              >
                <span>Total</span>
                <span className="tabular-nums">
                  S/ {formatCents(preview.totals.payableTotalCents)}
                </span>
              </div>
            </div>
          </div>

          {error && (
            <div
              role="alert"
              className="rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-sm text-[#B42318]"
            >
              {error}
            </div>
          )}
        </div>

        {/* Sticky footer action buttons */}
        <div className="border-t border-[#E5E5E5] bg-white p-4">
          <div className="grid grid-cols-2 gap-2.5">
            <button
              type="button"
              onClick={onCancel}
              disabled={emitting}
              className="min-h-[48px] rounded-xl border border-[#D4D4D4] bg-white px-3 py-2.5 text-sm font-semibold text-[#262626] transition-colors hover:bg-[#F5F5F2] disabled:opacity-40"
            >
              Volver a editar
            </button>
            <button
              type="button"
              onClick={onConfirm}
              disabled={emitting}
              className={`flex min-h-[48px] items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-sm font-bold shadow-sm transition-colors disabled:opacity-50 ${confirmButtonTheme}`}
            >
              {emitting && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>{emitting ? "Emitiendo..." : "Sí, emitir ahora"}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
