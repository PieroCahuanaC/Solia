import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  SELECTED_COMPANY_STORAGE_KEY,
  readStoredCompanyId,
  resolveSelectedCompanyId,
  syncSelectedCompanyId,
} from "../lib/companySelection";
import type { Company } from "../types/api";

const hycaCompany: Company = {
  id: "comp-hyca",
  ruc: "20601111111",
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

const pieroCompany: Company = {
  ...hycaCompany,
  id: "comp-piero",
  ruc: "20602222222",
  legal_name: "INVERSIONES PIERO H & C E.I.R.L.",
  trade_name: "INVERSIONES PIERO H & C E.I.R.L.",
};

vi.mock("../lib/supabase", () => ({
  isSupabaseConfigured: true,
  supabase: {
    auth: {
      getSession: async () => ({
        data: {
          session: {
            access_token: "test-jwt",
            user: { id: "user-1", email: "tienda@solia.pe" },
          },
        },
      }),
      onAuthStateChange: () => ({
        data: { subscription: { unsubscribe: () => {} } },
      }),
      signOut: async () => ({}),
      signInWithPassword: async () => ({ error: null }),
    },
  },
}));

import { App } from "../App";

afterEach(() => {
  window.localStorage.clear();
});

describe("Selected company localStorage fallback", () => {
  it("falls back to the first active company and updates localStorage when stored ID is missing", () => {
    window.localStorage.setItem(SELECTED_COMPANY_STORAGE_KEY, "comp-beta-deactivated");

    expect(resolveSelectedCompanyId([hycaCompany, pieroCompany], "comp-beta-deactivated")).toBe(
      hycaCompany.id
    );

    const synced = syncSelectedCompanyId([hycaCompany, pieroCompany], null);
    expect(synced).toBe(hycaCompany.id);
    expect(readStoredCompanyId()).toBe(hycaCompany.id);

    // Preserves valid selection when still active
    window.localStorage.setItem(SELECTED_COMPANY_STORAGE_KEY, pieroCompany.id);
    expect(syncSelectedCompanyId([hycaCompany, pieroCompany], null)).toBe(pieroCompany.id);
    expect(readStoredCompanyId()).toBe(pieroCompany.id);
  });

  it("recovers seamlessly in App when localStorage points to a deactivated Beta company", async () => {
    window.localStorage.setItem(SELECTED_COMPANY_STORAGE_KEY, "comp-beta-deactivated");

    const requestedUrls: string[] = [];
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      requestedUrls.push(url);

      if (url.endsWith("/health")) {
        return new Response(JSON.stringify({ status: "ok", service: "solia" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/v1/companies")) {
        return new Response(JSON.stringify([hycaCompany, pieroCompany]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/series") || url.includes("/products") || url.includes("/receipts")) {
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response("Not Found", { status: 404 });
    });

    try {
      render(<App />);

      // Automatically switches to INVERSIONES HYCA and updates localStorage without showing errors
      const selector = await screen.findByLabelText("Seleccionar empresa");
      await waitFor(() => {
        expect(selector).toHaveValue(hycaCompany.id);
      });
      expect(window.localStorage.getItem(SELECTED_COMPANY_STORAGE_KEY)).toBe(hycaCompany.id);

      // Direct Boleta/Factura form is rendered cleanly with ZERO Beta banner and ZERO stale-ID calls
      expect(screen.getByRole("button", { name: "BOLETA" })).toBeInTheDocument();
      expect(screen.queryByText(/MODO PRUEBA/i)).not.toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      expect(requestedUrls.some((url) => url.includes("comp-beta-deactivated"))).toBe(false);
    } finally {
      fetchSpy.mockRestore();
    }
  });
});
