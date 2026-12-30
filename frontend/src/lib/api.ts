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
import {
  type ErrorContext,
  getContextNetworkMessage,
  isNetworkOrTransientError,
  toUserFriendlyErrorMessage,
} from "./errors";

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
  /** Number of automatic retries for idempotent GET reads on transient network/502-504 errors. */
  readRetries?: number;
  /** Delay in milliseconds between idempotent GET retries. */
  readRetryDelayMs?: number;
}

interface RequestOptions {
  context: ErrorContext;
  retryRead?: boolean;
}

const DEFAULT_API_BASE_URL =
  ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://127.0.0.1:8000").replace(
    /\/+$/,
    ""
  );

const DEFAULT_READ_RETRIES = 2;
const DEFAULT_READ_RETRY_DELAY_MS = 1_500;
const TRANSIENT_GATEWAY_STATUSES = new Set([408, 502, 503, 504, 520, 522, 524]);

function delayMs(ms: number, signal?: AbortSignal | null): Promise<void> {
  if (ms <= 0) {
    return Promise.resolve();
  }
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const timer = globalThis.setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    function onAbort() {
      globalThis.clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    }
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

export function createSoliaApiClient(
  options: Partial<HttpClientOptions> & {
    getAccessToken: () => Promise<string | null>;
  }
): SoliaApiClient {
  const baseUrl = (options.baseUrl ?? DEFAULT_API_BASE_URL).replace(/\/+$/, "");
  const readRetries = options.readRetries ?? DEFAULT_READ_RETRIES;
  const readRetryDelayMs = options.readRetryDelayMs ?? DEFAULT_READ_RETRY_DELAY_MS;

  async function executeFetchOnce(
    path: string,
    init: RequestInit,
    context: ErrorContext
  ): Promise<Response> {
    const token = await options.getAccessToken();
    const headers = new Headers(init.headers);
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    if (init.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    let response: Response;
    try {
      response = await fetch(`${baseUrl}${path}`, {
        ...init,
        headers,
      });
    } catch (err) {
      if (init.signal?.aborted) {
        throw err;
      }
      throw new ApiError(0, "NETWORK_ERROR", toUserFriendlyErrorMessage(err, context));
    }

    if (response.status === 401) {
      options.onUnauthorized?.();
    }

    if (!response.ok) {
      if (TRANSIENT_GATEWAY_STATUSES.has(response.status)) {
        throw new ApiError(response.status, "NETWORK_ERROR", getContextNetworkMessage(context));
      }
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

  async function requestRaw(
    path: string,
    init: RequestInit = {},
    reqOptions: RequestOptions = { context: "read", retryRead: false }
  ): Promise<Response> {
    const maxAttempts = reqOptions.retryRead ? 1 + Math.max(0, readRetries) : 1;
    let attempt = 0;

    while (true) {
      attempt += 1;
      try {
        return await executeFetchOnce(path, init, reqOptions.context);
      } catch (err) {
        if (init.signal?.aborted) {
          throw err;
        }
        const canRetry =
          reqOptions.retryRead && attempt < maxAttempts && isNetworkOrTransientError(err);
        if (!canRetry) {
          throw err;
        }
        await delayMs(readRetryDelayMs, init.signal);
      }
    }
  }

  async function requestJson<T>(
    path: string,
    init: RequestInit = {},
    reqOptions: RequestOptions = { context: "read", retryRead: false }
  ): Promise<T> {
    const response = await requestRaw(path, init, reqOptions);
    return (await response.json()) as T;
  }

  return {
    checkHealth: async (signal) => {
      let response: Response;
      try {
        response = await fetch(`${baseUrl}/health`, {
          method: "GET",
          signal,
        });
      } catch (err) {
        if (signal?.aborted) {
          throw err;
        }
        throw new ApiError(0, "NETWORK_ERROR", getContextNetworkMessage("read"));
      }
      if (!response.ok) {
        throw new ApiError(
          response.status,
          "HEALTH_CHECK_FAILED",
          getContextNetworkMessage("read")
        );
      }
    },

    // listCompanies uses App-level runWithColdStartRetry (~70s), so single attempt here
    listCompanies: (signal) =>
      requestJson<Company[]>("/api/v1/companies", { signal }, { context: "read", retryRead: false }),

    listSeries: (companyId) =>
      requestJson<DocumentSeries[]>(
        `/api/v1/companies/${companyId}/series`,
        {},
        { context: "read", retryRead: true }
      ),

    listProducts: (companyId, query) => {
      const qs = query && query.trim() ? `?q=${encodeURIComponent(query.trim())}` : "";
      return requestJson<Product[]>(
        `/api/v1/companies/${companyId}/products${qs}`,
        {},
        { context: "read", retryRead: true }
      );
    },

    createProduct: (companyId, payload) =>
      requestJson<Product>(
        `/api/v1/companies/${companyId}/products`,
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
        { context: "write", retryRead: false }
      ),

    updateProduct: (companyId, productId, payload) =>
      requestJson<Product>(
        `/api/v1/companies/${companyId}/products/${productId}`,
        {
          method: "PATCH",
          body: JSON.stringify(payload),
        },
        { context: "write", retryRead: false }
      ),

    draftFromText: (companyId, text) =>
      requestJson<DraftReceiptResponse>(
        `/api/v1/companies/${companyId}/draft-from-text`,
        {
          method: "POST",
          body: JSON.stringify({ text }),
        },
        { context: "write", retryRead: false }
      ),

    lookupIdentity: (companyId, idType, idNumber) =>
      requestJson<IdentityLookupResponse>(
        `/api/v1/companies/${companyId}/identity/${encodeURIComponent(idType)}/${encodeURIComponent(
          idNumber.trim()
        )}`,
        {},
        { context: "read", retryRead: true }
      ),

    // CRITICAL: NEVER auto-retry POST /receipts to prevent duplicate SUNAT emissions
    emitReceipt: (companyId, payload) =>
      requestJson<EmitReceiptResponse>(
        `/api/v1/companies/${companyId}/receipts`,
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
        { context: "emit", retryRead: false }
      ),

    listReceipts: (companyId) =>
      requestJson<Receipt[]>(
        `/api/v1/companies/${companyId}/receipts`,
        {},
        { context: "read", retryRead: true }
      ),

    getReceipt: (receiptId) =>
      requestJson<Receipt>(
        `/api/v1/receipts/${receiptId}`,
        {},
        { context: "read", retryRead: true }
      ),

    // CRITICAL: NEVER auto-retry POST /void (Credit Note emission to SUNAT)
    voidReceipt: (receiptId, reasonDescription) =>
      requestJson<Receipt>(
        `/api/v1/receipts/${receiptId}/void`,
        {
          method: "POST",
          body: JSON.stringify({ reason_description: reasonDescription }),
        },
        { context: "emit", retryRead: false }
      ),

    reconcileReceipt: (receiptId) =>
      requestJson<Receipt>(
        `/api/v1/receipts/${receiptId}/reconcile`,
        {
          method: "POST",
        },
        { context: "write", retryRead: false }
      ),

    downloadReceiptPdf: async (receiptId) => {
      const response = await requestRaw(
        `/api/v1/receipts/${receiptId}/pdf?format=a4`,
        {},
        { context: "read", retryRead: true }
      );
      return {
        blob: await response.blob(),
        filename: extractFilenameFromDisposition(response.headers.get("Content-Disposition")),
      };
    },

    downloadReceiptXml: async (receiptId) => {
      const response = await requestRaw(
        `/api/v1/receipts/${receiptId}/xml`,
        {},
        { context: "read", retryRead: true }
      );
      return response.blob();
    },

    createShareLink: (receiptId, whatsappPhone) =>
      requestJson<ShareLinkResponse>(
        `/api/v1/receipts/${receiptId}/share-link`,
        {
          method: "POST",
          body: JSON.stringify({
            format: "a4",
            whatsapp_phone: whatsappPhone && whatsappPhone.trim() ? whatsappPhone.trim() : null,
          }),
        },
        { context: "write", retryRead: false }
      ),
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
