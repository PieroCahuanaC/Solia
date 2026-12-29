import type {
  Company,
  CreateProductPayload,
  CustomerIdType,
  DocumentSeries,
  DraftReceiptResponse,
  EmitReceiptPayload,
  EmitReceiptResponse,
  IdentityLookupResponse,
  Product,
  Receipt,
  ShareLinkResponse,
  UpdateProductPayload,
} from "../types/api";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export interface DownloadedFile {
  blob: Blob;
  filename: string | null;
}

export interface SoliaApiClient {
  checkHealth(signal?: AbortSignal): Promise<void>;
  listCompanies(signal?: AbortSignal): Promise<Company[]>;
  listSeries(companyId: string): Promise<DocumentSeries[]>;
  listProducts(companyId: string, query?: string): Promise<Product[]>;
  createProduct(companyId: string, payload: CreateProductPayload): Promise<Product>;
  updateProduct(
    companyId: string,
    productId: string,
    payload: UpdateProductPayload
  ): Promise<Product>;
  draftFromText(companyId: string, text: string): Promise<DraftReceiptResponse>;
  lookupIdentity(
    companyId: string,
    idType: CustomerIdType,
    idNumber: string
  ): Promise<IdentityLookupResponse>;
  emitReceipt(companyId: string, payload: EmitReceiptPayload): Promise<EmitReceiptResponse>;
  listReceipts(companyId: string): Promise<Receipt[]>;
  getReceipt(receiptId: string): Promise<Receipt>;
  voidReceipt(receiptId: string, reasonDescription: string): Promise<Receipt>;
  reconcileReceipt(receiptId: string): Promise<Receipt>;
  downloadReceiptPdf(receiptId: string): Promise<DownloadedFile>;
  downloadReceiptXml(receiptId: string): Promise<Blob>;
  createShareLink(receiptId: string, whatsappPhone?: string): Promise<ShareLinkResponse>;
}

interface HttpClientOptions {
  baseUrl: string;
  getAccessToken: () => Promise<string | null>;
  onUnauthorized?: () => void;
}

const DEFAULT_API_BASE_URL =
  ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://127.0.0.1:8000").replace(
    /\/+$/,
    ""
  );

export function createSoliaApiClient(options: Partial<HttpClientOptions> & {
  getAccessToken: () => Promise<string | null>;
}): SoliaApiClient {
  const baseUrl = (options.baseUrl ?? DEFAULT_API_BASE_URL).replace(/\/+$/, "");

  async function requestRaw(path: string, init: RequestInit = {}): Promise<Response> {
    const token = await options.getAccessToken();
    const headers = new Headers(init.headers);
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    if (init.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    const response = await fetch(`${baseUrl}${path}`, {
      ...init,
      headers,
    });

    if (response.status === 401) {
      options.onUnauthorized?.();
    }

    if (!response.ok) {
      let code = "HTTP_ERROR";
      let detail = `Error del servidor (${response.status}).`;
      try {
        const parsed = (await response.json()) as { code?: string; detail?: string };
        if (parsed.code) code = parsed.code;
        if (typeof parsed.detail === "string" && parsed.detail.trim()) {
          detail = parsed.detail;
        }
      } catch {
        // Non-JSON error body
      }
      throw new ApiError(response.status, code, detail);
    }

    return response;
  }

  async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
    const response = await requestRaw(path, init);
    return (await response.json()) as T;
  }

  return {
    checkHealth: async (signal) => {
      const response = await fetch(`${baseUrl}/health`, {
        method: "GET",
        signal,
      });
      if (!response.ok) {
        throw new ApiError(
          response.status,
          "HEALTH_CHECK_FAILED",
          `El servidor respondió con estado ${response.status}.`
        );
      }
    },

    listCompanies: (signal) => requestJson<Company[]>("/api/v1/companies", { signal }),

    listSeries: (companyId) =>
      requestJson<DocumentSeries[]>(`/api/v1/companies/${companyId}/series`),

    listProducts: (companyId, query) => {
      const qs = query && query.trim() ? `?q=${encodeURIComponent(query.trim())}` : "";
      return requestJson<Product[]>(`/api/v1/companies/${companyId}/products${qs}`);
    },

    createProduct: (companyId, payload) =>
      requestJson<Product>(`/api/v1/companies/${companyId}/products`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),

    updateProduct: (companyId, productId, payload) =>
      requestJson<Product>(`/api/v1/companies/${companyId}/products/${productId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),

    draftFromText: (companyId, text) =>
      requestJson<DraftReceiptResponse>(`/api/v1/companies/${companyId}/draft-from-text`, {
        method: "POST",
        body: JSON.stringify({ text }),
      }),

    lookupIdentity: (companyId, idType, idNumber) =>
      requestJson<IdentityLookupResponse>(
        `/api/v1/companies/${companyId}/identity/${encodeURIComponent(idType)}/${encodeURIComponent(
          idNumber.trim()
        )}`
      ),

    emitReceipt: (companyId, payload) =>
      requestJson<EmitReceiptResponse>(`/api/v1/companies/${companyId}/receipts`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),

    listReceipts: (companyId) =>
      requestJson<Receipt[]>(`/api/v1/companies/${companyId}/receipts`),

    getReceipt: (receiptId) => requestJson<Receipt>(`/api/v1/receipts/${receiptId}`),

    voidReceipt: (receiptId, reasonDescription) =>
      requestJson<Receipt>(`/api/v1/receipts/${receiptId}/void`, {
        method: "POST",
        body: JSON.stringify({ reason_description: reasonDescription }),
      }),

    reconcileReceipt: (receiptId) =>
      requestJson<Receipt>(`/api/v1/receipts/${receiptId}/reconcile`, {
        method: "POST",
      }),

    downloadReceiptPdf: async (receiptId) => {
      const response = await requestRaw(`/api/v1/receipts/${receiptId}/pdf?format=a4`);
      return {
        blob: await response.blob(),
        filename: extractFilenameFromDisposition(response.headers.get("Content-Disposition")),
      };
    },

    downloadReceiptXml: async (receiptId) => {
      const response = await requestRaw(`/api/v1/receipts/${receiptId}/xml`);
      return response.blob();
    },

    createShareLink: (receiptId, whatsappPhone) =>
      requestJson<ShareLinkResponse>(`/api/v1/receipts/${receiptId}/share-link`, {
        method: "POST",
        body: JSON.stringify({
          format: "a4",
          whatsapp_phone: whatsappPhone && whatsappPhone.trim() ? whatsappPhone.trim() : null,
        }),
      }),
  };
}

/** Extract a clean filename from an HTTP Content-Disposition header. */
export function extractFilenameFromDisposition(header: string | null): string | null {
  if (!header) {
    return null;
  }
  const utf8Match = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(header);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim());
    } catch {
      return utf8Match[1].trim();
    }
  }
  const quotedMatch = /filename\s*=\s*"([^"]+)"/i.exec(header);
  if (quotedMatch?.[1]) {
    return quotedMatch[1].trim();
  }
  const unquotedMatch = /filename\s*=\s*([^;\s]+)/i.exec(header);
  if (unquotedMatch?.[1]) {
    return unquotedMatch[1].trim();
  }
  return null;
}

/** Build a readable Emprender SUNAT-style PDF filename fallback from receipt metadata. */
export function buildFallbackPdfFilename(receipt: Receipt): string {
  const prefix =
    receipt.document_type === "01"
      ? "Factura"
      : receipt.document_type === "07"
        ? "NotaCredito"
        : "Boleta";
  const ruc = receipt.sunat_filename.split("-")[0]?.trim();
  if (ruc) {
    return `${prefix}-${ruc}-${receipt.series}-${receipt.correlative}.pdf`;
  }
  return `${prefix}-${receipt.series}-${receipt.correlative}.pdf`;
}

/** Open or trigger a browser download for a returned Blob (PDF/XML). */
export function triggerBlobDownload(blob: Blob, filename: string, openInNewTab = false): void {
  const url = URL.createObjectURL(blob);
  if (openInNewTab) {
    const opened = window.open(url, "_blank", "noopener,noreferrer");
    if (!opened) {
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
    }
  } else {
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
  }
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
