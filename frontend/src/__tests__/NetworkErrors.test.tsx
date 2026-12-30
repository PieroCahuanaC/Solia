import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CatalogView } from "../components/CatalogView";
import { EmitView } from "../components/EmitView";
import { LoginView } from "../components/LoginView";
import { createSoliaApiClient } from "../lib/api";
import {
  EMIT_NETWORK_ERROR_MESSAGE,
  LOGIN_NETWORK_ERROR_MESSAGE,
  READ_NETWORK_ERROR_MESSAGE,
  WRITE_NETWORK_ERROR_MESSAGE,
  toUserFriendlyErrorMessage,
} from "../lib/errors";
import type { Company, DocumentSeries } from "../types/api";

const testCompany: Company = {
  id: "comp-1",
  ruc: "20601234567",
  legal_name: "INVERSIONES HYCA C & H S.A.C.",
  trade_name: "INVERSIONES HYCA",
  ubigeo: "150142",
  address: "AV. EL SOL 1450",
  department: "LIMA",
  province: "LIMA",
  district: "VILLA EL SALVADOR",
  address_type_code: "0000",
  sunat_env: "prod",
  sol_user: "SOLIAAPI",
  is_active: true,
};

const testSeries: DocumentSeries[] = [
  {
    id: "ser-1",
    company_id: "comp-1",
    document_type: "03",
    series: "B001",
    current_correlative: 0,
    is_active: true,
  },
];

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Centralized friendly Spanish network error translation", () => {
  it("never exposes raw browser strings like Failed to fetch, Load failed, NetworkError, or AbortError", () => {
    const rawErrors: unknown[] = [
      new TypeError("Failed to fetch"),
      new TypeError("Load failed"),
      new TypeError("NetworkError when attempting to fetch resource."),
      new DOMException("The operation was aborted.", "AbortError"),
    ];

    for (const err of rawErrors) {
      const readMsg = toUserFriendlyErrorMessage(err, "read");
      const emitMsg = toUserFriendlyErrorMessage(err, "emit");
      const writeMsg = toUserFriendlyErrorMessage(err, "write");
      const loginMsg = toUserFriendlyErrorMessage(err, "login");

      for (const msg of [readMsg, emitMsg, writeMsg, loginMsg]) {
        expect(msg).not.toMatch(/failed to fetch|load failed|networkerror|aborterror|typeerror/i);
      }
      expect(readMsg).toBe(READ_NETWORK_ERROR_MESSAGE);
      expect(emitMsg).toBe(EMIT_NETWORK_ERROR_MESSAGE);
      expect(writeMsg).toBe(WRITE_NETWORK_ERROR_MESSAGE);
      expect(loginMsg).toBe(LOGIN_NETWORK_ERROR_MESSAGE);
    }
  });

  it("retries idempotent GET reads briefly on Failed to fetch and surfaces friendly Spanish if all retries fail", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(
        new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );

    const api = createSoliaApiClient({
      baseUrl: "https://api.solia.test",
      getAccessToken: async () => "token",
      readRetries: 2,
      readRetryDelayMs: 0,
    });

    const products = await api.listProducts("comp-1");
    expect(products).toEqual([]);
    expect(fetchMock).toHaveBeenCalledTimes(2);

    // When all attempts fail, throws friendly Spanish message (never "Failed to fetch")
    fetchMock.mockReset();
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(api.listProducts("comp-1")).rejects.toThrow(READ_NETWORK_ERROR_MESSAGE);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("NEVER auto-retries POST /receipts on Failed to fetch and warns user in EmitView to check Historial", async () => {
    const user = userEvent.setup();
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockRejectedValue(new TypeError("Failed to fetch"));

    const api = createSoliaApiClient({
      baseUrl: "https://api.solia.test",
      getAccessToken: async () => "token",
      readRetries: 2,
      readRetryDelayMs: 0,
    });

    render(
      <EmitView
        api={api}
        company={testCompany}
        seriesList={testSeries}
        products={[]}
        onReceiptIssued={vi.fn()}
      />
    );

    await user.type(screen.getByLabelText("Descripción ítem 1"), "SILLA DE METAL");
    await user.type(screen.getByLabelText("Precio S/ ítem 1"), "55.00");
    await user.click(screen.getByRole("button", { name: /Confirmar y emitir/i }));
    await user.click(screen.getByRole("button", { name: "Sí, emitir ahora" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/Historial/i);
    expect(alert).toHaveTextContent(EMIT_NETWORK_ERROR_MESSAGE);
    expect(alert.textContent).not.toMatch(/failed to fetch/i);

    // Crucial SUNAT safety: POST /receipts was called EXACTLY ONCE (zero silent retries)
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("sanitizes Failed to fetch in CatalogView and LoginView without exposing technical errors", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    const api = createSoliaApiClient({
      baseUrl: "https://api.solia.test",
      getAccessToken: async () => "token",
      readRetries: 0,
      readRetryDelayMs: 0,
    });

    const { unmount } = render(
      <CatalogView
        api={api}
        companyId="comp-1"
        products={[]}
        loading={false}
        onProductsChanged={vi.fn()}
      />
    );

    await user.click(screen.getByRole("button", { name: /Producto/i }));
    await user.type(screen.getByLabelText("Nombre"), "VELADOR");
    await user.type(screen.getByLabelText("Precio sugerido (S/)"), "120.00");
    await user.click(screen.getByRole("button", { name: "Guardar" }));

    const catalogAlert = await screen.findByRole("alert");
    expect(catalogAlert).toHaveTextContent(WRITE_NETWORK_ERROR_MESSAGE);
    expect(catalogAlert.textContent).not.toMatch(/failed to fetch/i);
    unmount();

    render(
      <LoginView
        onLogin={async () => {
          throw new TypeError("Failed to fetch");
        }}
      />
    );

    await user.type(screen.getByLabelText("Correo"), "tienda@solia.pe");
    await user.type(screen.getByLabelText("Contraseña"), "secret123");
    await user.click(screen.getByRole("button", { name: "Ingresar" }));

    await waitFor(() => {
      const loginAlert = screen.getByRole("alert");
      expect(loginAlert).toHaveTextContent(LOGIN_NETWORK_ERROR_MESSAGE);
      expect(loginAlert.textContent).not.toMatch(/failed to fetch/i);
    });
  });
});
