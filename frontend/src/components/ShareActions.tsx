import { ChevronDown, Download, MessageCircle, Share2 } from "lucide-react";
import { useEffect, useState } from "react";

import { type SoliaApiClient, triggerBlobDownload } from "../lib/api";
import { toUserFriendlyErrorMessage } from "../lib/errors";
import {
  buildCustomerPdfFilename,
  buildReceiptPdfFile,
  buildWhatsappChatOnlyUrl,
  canSharePdfFile,
  getCachedReceiptPdfBlob,
  loadReceiptPdfBlob,
} from "../lib/pdfShare";
import type { Receipt } from "../types/api";

interface ShareActionsProps {
  api: SoliaApiClient;
  receipt: Receipt;
  initialPhone?: string;
}

/** Direct PDF sharing via Web Share API + cached PDF download + URL-free unsaved WhatsApp chat. */
export function ShareActions({ api, receipt, initialPhone = "" }: ShareActionsProps) {
  const [phone, setPhone] = useState(initialPhone);
  const [busyAction, setBusyAction] = useState<"share" | "download" | "chat" | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Silently preload the PDF Blob in memory as soon as an ACCEPTED receipt is displayed
  useEffect(() => {
    if (!receipt.pdf_available) {
      return;
    }
    void loadReceiptPdfBlob(api, receipt.id).catch(() => {
      // Preload failures stay silent; explicit user actions surface friendly errors if retry fails
    });
  }, [api, receipt.id, receipt.pdf_available]);

  if (!receipt.pdf_available) {
    return null;
  }

  const filename = buildCustomerPdfFilename(receipt);

  async function ensurePdfBlob(): Promise<Blob> {
    const cached = getCachedReceiptPdfBlob(receipt.id);
    if (cached) {
      return cached;
    }
    return loadReceiptPdfBlob(api, receipt.id);
  }

  async function handleSharePdf() {
    setError(null);
    setNotice(null);
    setBusyAction("share");

    let blob: Blob;
    try {
      blob = await ensurePdfBlob();
    } catch (err) {
      setError(toUserFriendlyErrorMessage(err, "read", "No se pudo descargar el PDF."));
      setBusyAction(null);
      return;
    }

    const pdfFile = buildReceiptPdfFile(blob, receipt);

    if (!canSharePdfFile(pdfFile)) {
      triggerBlobDownload(blob, filename, false);
      setNotice("PDF descargado. Adjúntalo directamente en WhatsApp Web.");
      setBusyAction(null);
      return;
    }

    try {
      await navigator.share({
        files: [pdfFile],
        title: `Comprobante ${receipt.document_number}`,
        text: `Adjunto tu comprobante electrónico ${receipt.document_number}.`,
      });
    } catch (err) {
      const errName =
        typeof err === "object" && err !== null && "name" in err && typeof err.name === "string"
          ? err.name
          : "";
      if (errName === "AbortError") {
        // User dismissed the native share sheet; ignore silently
      } else if (errName === "NotAllowedError") {
        setNotice("PDF listo. Toca 'Compartir PDF' nuevamente para enviarlo.");
      } else {
        setError(
          toUserFriendlyErrorMessage(
            err,
            "write",
            "No se pudo abrir el menú de compartir. Puedes usar 'Descargar PDF'."
          )
        );
      }
    } finally {
      setBusyAction(null);
    }
  }

  async function handleDownloadPdf() {
    setError(null);
    setNotice(null);
    setBusyAction("download");
    try {
      const blob = await ensurePdfBlob();
      triggerBlobDownload(blob, filename, false);
    } catch (err) {
      setError(toUserFriendlyErrorMessage(err, "read", "No se pudo descargar el PDF."));
    } finally {
      setBusyAction(null);
    }
  }

  async function handleDownloadAndOpenChat() {
    setError(null);
    setNotice(null);
    const digits = phone.replace(/\D/g, "");
    if (digits.length !== 9) {
      setError("Ingresa un celular peruano de 9 dígitos.");
      return;
    }

    setBusyAction("chat");
    try {
      const blob = await ensurePdfBlob();
      triggerBlobDownload(blob, filename, false);
      const chatUrl = buildWhatsappChatOnlyUrl(digits, receipt.document_number);
      window.open(chatUrl, "_blank", "noopener,noreferrer");
      setNotice("PDF descargado. Adjúntalo directamente en el chat de WhatsApp.");
    } catch (err) {
      setError(toUserFriendlyErrorMessage(err, "read", "No se pudo descargar el PDF."));
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <div className="space-y-3">
      <button
        type="button"
        onClick={handleSharePdf}
        disabled={busyAction !== null}
        className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#111111] px-4 py-3 text-sm font-medium text-white transition-opacity hover:opacity-90 disabled:opacity-40"
      >
        <Share2 className="h-4 w-4" />
        <span>{busyAction === "share" ? "Preparando PDF..." : "Compartir PDF"}</span>
      </button>

      <button
        type="button"
        onClick={handleDownloadPdf}
        disabled={busyAction !== null}
        className="flex w-full items-center justify-center gap-2 rounded-xl border border-[#E5E5E5] bg-white px-4 py-2.5 text-sm font-medium text-[#111111] transition-colors hover:bg-[#F2F2EE] disabled:opacity-40"
      >
        <Download className="h-4 w-4" />
        <span>{busyAction === "download" ? "Descargando..." : "Descargar PDF"}</span>
      </button>

      {notice && (
        <p
          role="status"
          aria-live="polite"
          className="rounded-xl border border-[#E5E5E5] bg-white px-3.5 py-2.5 text-xs leading-relaxed text-[#3F3F46]"
        >
          {notice}
        </p>
      )}

      {error && (
        <p role="alert" className="text-sm text-[#B42318]">
          {error}
        </p>
      )}

      <details className="group rounded-xl border border-[#E5E5E5] bg-white">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3.5 py-2.5 text-xs font-medium text-[#525252] hover:text-[#111111]">
          <span>¿Número no guardado en WhatsApp?</span>
          <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" />
        </summary>

        <div className="space-y-2.5 border-t border-[#E5E5E5] p-3.5">
          <div className="flex gap-2">
            <input
              type="tel"
              inputMode="numeric"
              aria-label="Celular WhatsApp"
              placeholder="999 999 999"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              className="min-w-0 flex-1 rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-3 py-2 text-sm text-[#111111] tabular-nums outline-none focus:border-[#111111] focus:bg-white"
            />
            <button
              type="button"
              onClick={handleDownloadAndOpenChat}
              disabled={busyAction !== null}
              className="flex shrink-0 items-center gap-1.5 rounded-lg border border-[#111111] bg-white px-3 py-2 text-xs font-medium text-[#111111] transition-colors hover:bg-[#111111] hover:text-white disabled:opacity-40"
            >
              <MessageCircle className="h-3.5 w-3.5" />
              <span>
                {busyAction === "chat" ? "Abriendo..." : "Descargar PDF y abrir chat"}
              </span>
            </button>
          </div>
        </div>
      </details>
    </div>
  );
}
