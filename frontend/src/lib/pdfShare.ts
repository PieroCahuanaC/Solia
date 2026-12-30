import type { SoliaApiClient } from "./api";
import type { Receipt } from "../types/api";

const MAX_CACHED_PDFS = 25;
const pdfBlobCache = new Map<string, Blob>();
const inFlightPdfRequests = new Map<string, Promise<Blob>>();

/** Build a clean, customer-facing PDF filename without internal RUC clutter. */
export function buildCustomerPdfFilename(receipt: Pick<Receipt, "document_type" | "series" | "correlative">): string {
  const prefix =
    receipt.document_type === "03"
      ? "Boleta"
      : receipt.document_type === "01"
        ? "Factura"
        : "Comprobante";
  return `${prefix}-${receipt.series}-${receipt.correlative}.pdf`;
}

/** Return the cached PDF Blob for a receipt if already preloaded in memory. */
export function getCachedReceiptPdfBlob(receiptId: string): Blob | null {
  return pdfBlobCache.get(receiptId) ?? null;
}

function storeCachedPdfBlob(receiptId: string, blob: Blob): void {
  if (pdfBlobCache.has(receiptId)) {
    pdfBlobCache.delete(receiptId);
  }
  pdfBlobCache.set(receiptId, blob);
  if (pdfBlobCache.size > MAX_CACHED_PDFS) {
    const oldestKey = pdfBlobCache.keys().next().value;
    if (oldestKey !== undefined) {
      pdfBlobCache.delete(oldestKey);
    }
  }
}

/**
 * Load a receipt's PDF Blob via the authenticated endpoint with in-memory caching
 * and in-flight deduplication so preloading + sharing/downloading never double-fetches.
 */
export function loadReceiptPdfBlob(api: SoliaApiClient, receiptId: string): Promise<Blob> {
  const cached = pdfBlobCache.get(receiptId);
  if (cached) {
    return Promise.resolve(cached);
  }

  const pending = inFlightPdfRequests.get(receiptId);
  if (pending) {
    return pending;
  }

  const request = Promise.resolve()
    .then(() => api.downloadReceiptPdf(receiptId))
    .then((result) => {
      if (!result?.blob) {
        throw new Error("No se pudo obtener el PDF.");
      }
      storeCachedPdfBlob(receiptId, result.blob);
      return result.blob;
    })
    .finally(() => {
      inFlightPdfRequests.delete(receiptId);
    });

  inFlightPdfRequests.set(receiptId, request);
  return request;
}

/** Clear cached PDF blobs (used in tests for isolation). */
export function clearPdfBlobCache(): void {
  pdfBlobCache.clear();
  inFlightPdfRequests.clear();
}

/** Construct a shareable PDF File with application/pdf MIME type and friendly filename. */
export function buildReceiptPdfFile(blob: Blob, receipt: Pick<Receipt, "document_type" | "series" | "correlative">): File {
  return new File([blob], buildCustomerPdfFilename(receipt), {
    type: "application/pdf",
  });
}

/** Verify real Web Share API Level 2 file sharing support in the current browser. */
export function canSharePdfFile(file: File): boolean {
  if (typeof navigator === "undefined") {
    return false;
  }
  if (typeof navigator.share !== "function" || typeof navigator.canShare !== "function") {
    return false;
  }
  try {
    return navigator.canShare({ files: [file] });
  } catch {
    return false;
  }
}

/** Build a clean wa.me deep link for unsaved Peruvian phone numbers WITHOUT any URL in the text. */
export function buildWhatsappChatOnlyUrl(phone9Digits: string, documentNumber: string): string {
  const message = `Hola, te adjunto tu comprobante electrónico ${documentNumber}.`;
  return `https://wa.me/51${phone9Digits}?text=${encodeURIComponent(message)}`;
}
