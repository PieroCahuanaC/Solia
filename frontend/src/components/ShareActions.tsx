import { Check, Copy, Download, Send } from "lucide-react";
import { useState } from "react";

import {
  buildFallbackPdfFilename,
  type SoliaApiClient,
  triggerBlobDownload,
} from "../lib/api";
import type { Receipt } from "../types/api";

interface ShareActionsProps {
  api: SoliaApiClient;
  receipt: Receipt;
  initialPhone?: string;
}

/** A4 PDF download + 1-tap Peruvian WhatsApp share + Copy link for ACCEPTED receipts. */
export function ShareActions({ api, receipt, initialPhone = "" }: ShareActionsProps) {
  const [phone, setPhone] = useState(initialPhone);
  const [busyAction, setBusyAction] = useState<"pdf" | "whatsapp" | "copy" | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!receipt.pdf_available) {
    return null;
  }

  async function handleDownloadPdf() {
    setError(null);
    setBusyAction("pdf");
    try {
      const { blob, filename } = await api.downloadReceiptPdf(receipt.id);
      triggerBlobDownload(blob, filename ?? buildFallbackPdfFilename(receipt), false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo descargar el PDF.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleWhatsappShare() {
    setError(null);
    const digits = phone.replace(/\D/g, "");
    if (digits.length !== 9) {
      setError("Ingresa un celular peruano de 9 dígitos.");
      return;
    }
    setBusyAction("whatsapp");
    try {
      const link = await api.createShareLink(receipt.id, digits);
      if (link.wa_me_url) {
        window.open(link.wa_me_url, "_blank", "noopener,noreferrer");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo generar el enlace de WhatsApp.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleCopyLink() {
    setError(null);
    setBusyAction("copy");
    try {
      const link = await api.createShareLink(receipt.id);
      if (navigator.clipboard) {
        await navigator.clipboard.writeText(link.pdf_url);
      }
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2500);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo copiar el enlace.");
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <div className="space-y-3">
      <button
        type="button"
        onClick={handleDownloadPdf}
        disabled={busyAction !== null}
        className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#111111] px-4 py-3 text-sm font-medium text-white transition-opacity hover:opacity-90 disabled:opacity-40"
      >
        <Download className="h-4 w-4" />
        <span>{busyAction === "pdf" ? "Descargando..." : "Descargar PDF"}</span>
      </button>

      <div className="rounded-xl border border-[#E5E5E5] bg-white p-3.5">
        <div className="flex gap-2">
          <input
            type="tel"
            inputMode="numeric"
            aria-label="Celular WhatsApp"
            placeholder="999 999 999"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            className="min-w-0 flex-1 rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-3 py-2.5 text-sm text-[#111111] tabular-nums outline-none focus:border-[#111111] focus:bg-white"
          />
          <button
            type="button"
            onClick={handleWhatsappShare}
            disabled={busyAction !== null}
            className="flex shrink-0 items-center gap-1.5 rounded-lg border border-[#111111] bg-white px-3.5 py-2.5 text-sm font-medium text-[#111111] transition-colors hover:bg-[#111111] hover:text-white disabled:opacity-40"
          >
            <Send className="h-4 w-4" />
            <span>{busyAction === "whatsapp" ? "Abriendo..." : "Enviar por WhatsApp"}</span>
          </button>
        </div>

        <button
          type="button"
          onClick={handleCopyLink}
          disabled={busyAction !== null}
          className="mt-2.5 flex w-full items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-medium text-[#525252] transition-colors hover:bg-[#F7F7F5] hover:text-[#111111]"
        >
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          <span>{copied ? "Enlace copiado" : "Copiar enlace"}</span>
        </button>
      </div>

      {error && (
        <p role="alert" className="text-sm text-[#B42318]">
          {error}
        </p>
      )}
    </div>
  );
}
