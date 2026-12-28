import { ChevronRight } from "lucide-react";

import { formatDecimalString, formatPeruvianDate } from "../lib/money";
import type { Receipt } from "../types/api";
import { ListSkeleton } from "./ListSkeleton";

interface HistoryViewProps {
  receipts: Receipt[];
  loading: boolean;
  error: string | null;
  onSelectReceipt: (receipt: Receipt) => void;
}

/** Rule #6: Badges are rendered STRICTLY for exceptions (Pendiente, Rechazado, Anulado).
 *  Normal ACCEPTED receipts render ZERO badges.
 */
function ExceptionBadge({ receipt }: { receipt: Receipt }) {
  if (receipt.status === "PENDING_VERIFICATION") {
    return (
      <span className="rounded-md bg-[#FEF3C7] px-2 py-0.5 text-[11px] font-medium text-[#92400E]">
        Pendiente
      </span>
    );
  }
  if (receipt.status === "REJECTED") {
    return (
      <span className="rounded-md bg-[#FEE2E2] px-2 py-0.5 text-[11px] font-medium text-[#991B1B]">
        Rechazado
      </span>
    );
  }
  if (receipt.is_voided) {
    return (
      <span className="rounded-md bg-[#EDEDEA] px-2 py-0.5 text-[11px] font-medium text-[#525252]">
        Anulado
      </span>
    );
  }
  return null;
}

export function HistoryView({ receipts, loading, error, onSelectReceipt }: HistoryViewProps) {
  if (loading) {
    return <ListSkeleton rows={5} />;
  }

  if (error) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-[#E5E5E5] bg-white p-4 text-sm text-[#B42318]"
      >
        {error}
      </div>
    );
  }

  if (receipts.length === 0) {
    return (
      <div className="rounded-2xl border border-[#E5E5E5] bg-white px-4 py-10 text-center text-sm text-[#666666]">
        Aún no hay comprobantes emitidos.
      </div>
    );
  }

  return (
    <div className="divide-y divide-[#E5E5E5] overflow-hidden rounded-2xl border border-[#E5E5E5] bg-white">
      {receipts.map((receipt) => (
        <button
          key={receipt.id}
          type="button"
          onClick={() => onSelectReceipt(receipt)}
          className="flex min-h-[60px] w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-[#F7F7F5]"
        >
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold text-[#111111] tabular-nums">
                {receipt.document_number}
              </span>
              <ExceptionBadge receipt={receipt} />
            </div>
            <p className="mt-0.5 truncate text-xs text-[#666666]">
              {receipt.customer.legal_name} · {formatPeruvianDate(receipt.issue_date)}
            </p>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <span className="text-sm font-semibold text-[#111111] tabular-nums">
              S/ {formatDecimalString(receipt.payable_total)}
            </span>
            <ChevronRight className="h-4 w-4 text-[#A3A3A3]" />
          </div>
        </button>
      ))}
    </div>
  );
}
