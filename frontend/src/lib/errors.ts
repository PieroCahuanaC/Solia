export type ErrorContext = "read" | "emit" | "write" | "login";

export const READ_NETWORK_ERROR_MESSAGE =
  "No se pudo conectar con el servidor. Es posible que esté iniciando; espera unos segundos e intenta de nuevo.";

export const EMIT_NETWORK_ERROR_MESSAGE =
  "Se perdió la conexión al enviar el comprobante. Revisa el Historial antes de volver a emitir para evitar duplicados.";

export const WRITE_NETWORK_ERROR_MESSAGE =
  "No se pudo conectar con el servidor. Verifica tu conexión e intenta nuevamente.";

export const LOGIN_NETWORK_ERROR_MESSAGE =
  "No se pudo conectar para iniciar sesión. Verifica tu conexión e intenta nuevamente.";

const TRANSIENT_STATUS_CODES = new Set([0, 408, 502, 503, 504, 520, 522, 524]);

const RAW_NETWORK_ERROR_PATTERNS: ReadonlyArray<RegExp> = [
  /failed to fetch/i,
  /load failed/i,
  /network\s*error/i,
  /network request failed/i,
  /fetch failed/i,
  /the internet connection appears to be offline/i,
  /abort(ed|error)/i,
  /signal is aborted/i,
  /the operation was aborted/i,
  /econnrefused/i,
  /err_network/i,
  /typeerror/i,
];

interface StatusBearingError {
  status?: unknown;
  code?: unknown;
  name?: unknown;
  message?: unknown;
}

/** Return true if a message looks like a raw technical browser/fetch error string. */
export function isRawNetworkErrorMessage(message: string): boolean {
  const trimmed = message.trim();
  if (!trimmed) {
    return false;
  }
  return RAW_NETWORK_ERROR_PATTERNS.some((pattern) => pattern.test(trimmed));
}

/** Return true when an error represents a network drop, timeout, or transient gateway (502/503/504). */
export function isNetworkOrTransientError(error: unknown): boolean {
  if (error instanceof TypeError) {
    return true;
  }
  if (error instanceof DOMException && error.name === "AbortError") {
    return true;
  }
  if (typeof error === "object" && error !== null) {
    const candidate = error as StatusBearingError;
    if (typeof candidate.status === "number" && TRANSIENT_STATUS_CODES.has(candidate.status)) {
      return true;
    }
    if (candidate.code === "NETWORK_ERROR") {
      return true;
    }
    if (candidate.name === "AbortError") {
      return true;
    }
    if (typeof candidate.message === "string" && isRawNetworkErrorMessage(candidate.message)) {
      return true;
    }
  }
  return false;
}

export function getContextNetworkMessage(context: ErrorContext): string {
  switch (context) {
    case "emit":
      return EMIT_NETWORK_ERROR_MESSAGE;
    case "read":
      return READ_NETWORK_ERROR_MESSAGE;
    case "login":
      return LOGIN_NETWORK_ERROR_MESSAGE;
    case "write":
    default:
      return WRITE_NETWORK_ERROR_MESSAGE;
  }
}

/** Convert any thrown error into a plain Peruvian Spanish user-facing message (never raw fetch errors). */
export function toUserFriendlyErrorMessage(
  error: unknown,
  context: ErrorContext = "write",
  fallback?: string
): string {
  if (isNetworkOrTransientError(error)) {
    return getContextNetworkMessage(context);
  }
  if (error instanceof Error) {
    const msg = error.message.trim();
    if (msg && !isRawNetworkErrorMessage(msg)) {
      return msg;
    }
  }
  return fallback ?? getContextNetworkMessage(context);
}
