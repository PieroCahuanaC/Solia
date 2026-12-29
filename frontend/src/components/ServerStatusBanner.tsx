import { Loader2, RefreshCw } from "lucide-react";

import { COLD_START_MESSAGE, COLD_START_TIMEOUT_MESSAGE } from "../lib/wakeup";

interface ServerStatusBannerProps {
  mode: "waking" | "error";
  errorMessage?: string | null;
  onRetry?: () => void;
}

/** Minimalist cold-start notice with spinner (after 3s) or manual retry state (after ~70s). */
export function ServerStatusBanner({ mode, errorMessage, onRetry }: ServerStatusBannerProps) {
  if (mode === "waking") {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex items-start gap-3 rounded-2xl border border-[#E5E5E5] bg-white p-4 text-sm text-[#3F3F46]"
      >
        <Loader2 className="mt-0.5 h-4 w-4 shrink-0 animate-spin text-[#111111]" aria-hidden="true" />
        <p className="leading-relaxed">{COLD_START_MESSAGE}</p>
      </div>
    );
  }

  return (
    <div
      role="alert"
      className="space-y-3 rounded-2xl border border-[#E5E5E5] bg-white p-5 text-sm text-[#525252]"
    >
      <p className="font-medium text-[#111111]">No se pudo conectar con el servidor.</p>
      <p className="text-xs leading-relaxed text-[#666666]">
        {errorMessage?.trim() || COLD_START_TIMEOUT_MESSAGE}
      </p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-2 rounded-lg bg-[#111111] px-4 py-2 text-xs font-medium text-white transition-opacity hover:opacity-90"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Reintentar</span>
        </button>
      )}
    </div>
  );
}
