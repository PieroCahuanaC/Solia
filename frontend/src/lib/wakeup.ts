import { ApiError } from "./api";

export const COLD_START_MESSAGE =
  "Conectando con el servidor... Si estuvo inactivo, puede tardar unos 30 a 50 segundos. Espera un momento.";

export const COLD_START_TIMEOUT_MESSAGE =
  "El servidor tardó demasiado en responder. Verifica tu conexión e intenta nuevamente.";

export const SLOW_THRESHOLD_MS = 3_000;
export const DEFAULT_MAX_WAIT_MS = 70_000;
export const DEFAULT_RETRY_DELAY_MS = 3_000;
export const DEFAULT_ATTEMPT_TIMEOUT_MS = 35_000;

const TRANSIENT_HTTP_STATUSES = new Set([0, 408, 502, 503, 504, 520, 522, 524]);

/** Return true for errors typically caused by a sleeping Render instance booting up. */
export function isTransientWakeupError(error: unknown): boolean {
  if (error instanceof ApiError) {
    return TRANSIENT_HTTP_STATUSES.has(error.status);
  }
  if (error instanceof DOMException && error.name === "AbortError") {
    return true;
  }
  if (error instanceof Error) {
    if (error.name === "AbortError") {
      return true;
    }
    // Browser fetch rejects with TypeError on network / CORS-during-502 / connection reset errors
    if (error instanceof TypeError) {
      return true;
    }
  }
  return false;
}

export interface ColdStartRetryOptions {
  /** External signal to cancel retries cleanly (e.g., on component unmount). */
  signal?: AbortSignal;
  /** Delay before notifying the UI that the backend is taking longer than expected. */
  slowThresholdMs?: number;
  /** Total time budget across retries before surfacing a manual retry button. */
  maxWaitMs?: number;
  /** Pause between retry attempts after a transient error (502/503/network/timeout). */
  retryDelayMs?: number;
  /** Maximum duration for a single HTTP attempt before timing out and retrying. */
  attemptTimeoutMs?: number;
  /** Called once if the operation has not completed within ``slowThresholdMs``. */
  onSlow?: () => void;
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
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

/**
 * Execute an initial backend request with Render cold-start tolerance:
 * - Notifies ``onSlow`` if the request takes longer than ``slowThresholdMs`` (3s).
 * - Automatically retries transient 502/503/504, network, and per-attempt timeout errors
 *   within ``maxWaitMs`` (~70s) without swallowing permanent 4xx errors (like 401/403).
 */
export async function runWithColdStartRetry<T>(
  operation: (attemptSignal: AbortSignal) => Promise<T>,
  options: ColdStartRetryOptions = {}
): Promise<T> {
  const {
    signal: externalSignal,
    slowThresholdMs = SLOW_THRESHOLD_MS,
    maxWaitMs = DEFAULT_MAX_WAIT_MS,
    retryDelayMs = DEFAULT_RETRY_DELAY_MS,
    attemptTimeoutMs = DEFAULT_ATTEMPT_TIMEOUT_MS,
    onSlow,
  } = options;

  const deadline = Date.now() + maxWaitMs;
  let slowTimer: ReturnType<typeof globalThis.setTimeout> | undefined;

  if (onSlow) {
    slowTimer = globalThis.setTimeout(() => {
      if (!externalSignal?.aborted) {
        onSlow();
      }
    }, slowThresholdMs);
  }

  let lastError: unknown;

  try {
    while (true) {
      if (externalSignal?.aborted) {
        throw new DOMException("Aborted", "AbortError");
      }

      const remainingMs = deadline - Date.now();
      if (remainingMs <= 0) {
        throw lastError instanceof Error ? lastError : new Error(COLD_START_TIMEOUT_MESSAGE);
      }

      const attemptController = new AbortController();
      const thisAttemptTimeout = Math.min(attemptTimeoutMs, remainingMs);
      const onExternalAbort = () => attemptController.abort();
      externalSignal?.addEventListener("abort", onExternalAbort, { once: true });

      const attemptTimer = globalThis.setTimeout(() => {
        attemptController.abort();
      }, thisAttemptTimeout);

      try {
        return await operation(attemptController.signal);
      } catch (err) {
        if (externalSignal?.aborted) {
          throw err;
        }
        lastError = err;

        const timeLeft = deadline - Date.now();
        if (!isTransientWakeupError(err) || timeLeft <= 0) {
          throw err;
        }

        await sleep(Math.min(retryDelayMs, timeLeft), externalSignal);
      } finally {
        globalThis.clearTimeout(attemptTimer);
        externalSignal?.removeEventListener("abort", onExternalAbort);
      }
    }
  } finally {
    if (slowTimer !== undefined) {
      globalThis.clearTimeout(slowTimer);
    }
  }
}
