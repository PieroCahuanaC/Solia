import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { LoginView } from "../components/LoginView";
import { ServerStatusBanner } from "../components/ServerStatusBanner";
import { ApiError } from "../lib/api";
import {
  COLD_START_MESSAGE,
  isTransientWakeupError,
  runWithColdStartRetry,
} from "../lib/wakeup";

describe("Cold-start wake-up retry logic", () => {
  it("classifies 502/503/504 and network errors as transient, while keeping 401/422 permanent", () => {
    expect(isTransientWakeupError(new ApiError(502, "HTTP_ERROR", "Bad Gateway"))).toBe(true);
    expect(isTransientWakeupError(new ApiError(503, "HTTP_ERROR", "Service Unavailable"))).toBe(true);
    expect(isTransientWakeupError(new TypeError("Failed to fetch"))).toBe(true);
    expect(isTransientWakeupError(new DOMException("Aborted", "AbortError"))).toBe(true);

    expect(isTransientWakeupError(new ApiError(401, "UNAUTHORIZED", "Invalid JWT"))).toBe(false);
    expect(isTransientWakeupError(new ApiError(422, "VALIDATION", "Bad input"))).toBe(false);
  });

  it("retries transient 502/503 errors automatically and triggers onSlow after threshold", async () => {
    vi.useFakeTimers();
    try {
      const onSlow = vi.fn();
      let attempts = 0;

      const operation = vi.fn(async () => {
        attempts += 1;
        if (attempts === 1) {
          throw new ApiError(502, "HTTP_ERROR", "Bad Gateway");
        }
        if (attempts === 2) {
          throw new ApiError(503, "HTTP_ERROR", "Booting");
        }
        return ["ok"];
      });

      const promise = runWithColdStartRetry(operation, {
        slowThresholdMs: 3_000,
        retryDelayMs: 2_000,
        maxWaitMs: 70_000,
        onSlow,
      });

      // Advance past first retry (2s) and slow threshold (3s) and second retry (4s)
      await vi.advanceTimersByTimeAsync(5_000);

      const result = await promise;
      expect(result).toEqual(["ok"]);
      expect(attempts).toBe(3);
      expect(onSlow).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("does NOT trigger onSlow when the server responds quickly", async () => {
    vi.useFakeTimers();
    try {
      const onSlow = vi.fn();
      const result = await runWithColdStartRetry(async () => "ready", {
        slowThresholdMs: 3_000,
        onSlow,
      });
      await vi.advanceTimersByTimeAsync(5_000);
      expect(result).toBe("ready");
      expect(onSlow).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });

  it("stops retrying after maxWaitMs budget is exhausted", async () => {
    vi.useFakeTimers();
    try {
      const operation = vi.fn(async () => {
        throw new ApiError(503, "HTTP_ERROR", "Still booting");
      });

      const promise = runWithColdStartRetry(operation, {
        slowThresholdMs: 3_000,
        retryDelayMs: 10_000,
        maxWaitMs: 25_000,
      });
      const rejection = expect(promise).rejects.toThrow("Still booting");

      await vi.advanceTimersByTimeAsync(30_000);
      await rejection;
      expect(operation.mock.calls.length).toBeGreaterThanOrEqual(2);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("ServerStatusBanner and LoginView cold-start UX", () => {
  it("shows the exact Spanish cold-start message on LoginView only when waking slowly and hides it when ready", () => {
    const { rerender } = render(
      <LoginView onLogin={vi.fn()} serverStatus="waking" showSlowWakeup={false} />
    );
    expect(screen.queryByText(COLD_START_MESSAGE)).not.toBeInTheDocument();

    rerender(<LoginView onLogin={vi.fn()} serverStatus="waking" showSlowWakeup={true} />);
    expect(screen.getByRole("status")).toHaveTextContent(COLD_START_MESSAGE);

    rerender(<LoginView onLogin={vi.fn()} serverStatus="ready" showSlowWakeup={false} />);
    expect(screen.queryByText(COLD_START_MESSAGE)).not.toBeInTheDocument();
  });

  it("shows a Reintentar button after timeout and invokes onRetry when clicked", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();

    render(<ServerStatusBanner mode="error" onRetry={onRetry} />);

    expect(screen.getByRole("alert")).toHaveTextContent(/No se pudo conectar con el servidor/i);
    await user.click(screen.getByRole("button", { name: /Reintentar/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});
