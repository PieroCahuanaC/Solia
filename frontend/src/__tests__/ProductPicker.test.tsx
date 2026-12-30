import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AppShell } from "../components/AppShell";
import { CatalogView } from "../components/CatalogView";
import { EmitView } from "../components/EmitView";
import type { SoliaApiClient } from "../lib/api";
import { matchesAccentInsensitive, normalizeSearchText, toUpperSpanish } from "../lib/text";
import type { Company, DocumentSeries, Product, Receipt } from "../types/api";

const company: Company = {
  id: "comp-hyca",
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

const seriesList: DocumentSeries[] = [
  {
    id: "ser-b001",
    company_id: "comp-hyca",
    document_type: "03",
    series: "B001",
    current_correlative: 0,
    is_active: true,
  },
];

const catalogProducts: Product[] = [
  {
    id: "prod-comoda",
    company_id: "comp-hyca",
    canonical_name: "CÓMODA DE MELAMINA 1.20M CON ESPEJO",
    category: "Dormitorio",
    suggested_price: "360.00",
    min_price: "320.00",
    is_active: true,
  },
  {
    id: "prod-colchon",
    company_id: "comp-hyca",
    canonical_name: "COLCHÓN CISNE 2 PLZ",
    category: "Dormitorio",
    suggested_price: "420.00",
    min_price: "380.00",
    is_active: true,
  },
  {
    id: "prod-sofa",
    company_id: "comp-hyca",
    canonical_name: "SOFÁ CAMA 3 CUERPOS",
    category: "Sala",
    suggested_price: "890.00",
    min_price: null,
    is_active: true,
  },
];

const acceptedReceipt: Receipt = {
  id: "rec-99",
  company_id: "comp-hyca",
  reference_receipt_id: null,
  document_type: "03",
  series: "B001",
  correlative: 1,
  document_number: "B001-1",
  sunat_filename: "20601234567-03-B001-1",
  issue_date: "2026-12-29",
  issue_time: "14:55:00",
  customer: { id_type: "-", id_number: "-", legal_name: "CLIENTE VARIOS" },
  currency: "PEN",
  igv_rate: "0.18",
  op_gravada: "38.14",
  total_igv: "6.86",
  payable_total: "45.00",
  status: "ACCEPTED",
  digest_value: "DIG==",
  sunat_code: "0",
  sunat_description: "Aceptada",
  sunat_notes: [],
  reference_document_number: null,
  credit_note_reason_code: null,
  credit_note_reason_description: null,
  pdf_available: true,
  is_voided: false,
  created_at: "2026-12-29T19:55:00Z",
  items: [],
};

function makeFakeApi(): SoliaApiClient {
  return {
    checkHealth: vi.fn().mockResolvedValue(undefined),
    listCompanies: vi.fn(),
    listSeries: vi.fn(),
    listProducts: vi.fn(),
    createProduct: vi.fn().mockImplementation(async (_companyId, payload) => ({
      id: "prod-new",
      company_id: "comp-hyca",
      canonical_name: payload.canonical_name,
      category: payload.category ?? null,
      suggested_price: payload.suggested_price,
      min_price: payload.min_price ?? null,
      is_active: true,
    })),
    updateProduct: vi.fn(),
    draftFromText: vi.fn(),
    lookupIdentity: vi.fn(),
    emitReceipt: vi.fn().mockResolvedValue({ receipt: acceptedReceipt, warnings: [] }),
    listReceipts: vi.fn(),
    getReceipt: vi.fn(),
    voidReceipt: vi.fn(),
    reconcileReceipt: vi.fn(),
    downloadReceiptPdf: vi.fn(),
    downloadReceiptXml: vi.fn(),
    createShareLink: vi.fn(),
  };
}

describe("Diacritic normalization helpers", () => {
  it("normalizes accents cleanly while preserving Spanish uppercase characters", () => {
    expect(normalizeSearchText("  CÓMODA DE MELAMINA 1.20M ")).toBe("comoda de melamina 1.20m");
    expect(matchesAccentInsensitive("comoda", "CÓMODA DE MELAMINA 1.20M")).toBe(true);
    expect(matchesAccentInsensitive("colchon", "COLCHÓN CISNE 2 PLZ")).toBe(true);
    expect(matchesAccentInsensitive("sofa", "SOFÁ CAMA 3 CUERPOS")).toBe(true);
    expect(toUpperSpanish("  planchador ñandú  ")).toBe("PLANCHADOR ÑANDÚ");
  });
});

describe("ProductPickerModal and uppercase normalization in EmitView", () => {
  it("opens modal (without native datalist), filters accent-insensitively, autocompletes price, and supports free-text uppercase emission", async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();

    const { container } = render(
      <EmitView
        api={api}
        company={company}
        seriesList={seriesList}
        products={catalogProducts}
        onReceiptIssued={vi.fn()}
      />
    );

    // Direct form renders immediately (no "Nueva boleta" step, no native <datalist>)
    expect(container.querySelector("datalist")).toBeNull();

    // Open mobile-first product picker modal
    await user.click(screen.getByRole("button", { name: "Buscar producto ítem 1" }));
    const dialog = screen.getByRole("dialog", { name: "Seleccionar producto" });
    const searchInput = within(dialog).getByLabelText("Buscar producto en catálogo");

    // Filter without accents: "comoda" finds "CÓMODA DE MELAMINA 1.20M CON ESPEJO"
    await user.type(searchInput, "comoda");
    expect(within(dialog).getByText("CÓMODA DE MELAMINA 1.20M CON ESPEJO")).toBeInTheDocument();
    expect(within(dialog).getByText("Dormitorio")).toBeInTheDocument();
    expect(within(dialog).getByText("S/ 360.00")).toBeInTheDocument();
    expect(within(dialog).queryByText("SOFÁ CAMA 3 CUERPOS")).not.toBeInTheDocument();

    // Select product -> closes modal, populates description + suggested_price
    await user.click(within(dialog).getByText("CÓMODA DE MELAMINA 1.20M CON ESPEJO"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Descripción ítem 1")).toHaveValue(
      "CÓMODA DE MELAMINA 1.20M CON ESPEJO"
    );
    expect(screen.getByLabelText("Precio S/ ítem 1")).toHaveValue("360.00");

    // Open modal again and pick a free-text product not in catalog
    await user.click(screen.getByRole("button", { name: "Buscar producto ítem 1" }));
    const dialog2 = screen.getByRole("dialog", { name: "Seleccionar producto" });
    const searchInput2 = within(dialog2).getByLabelText("Buscar producto en catálogo");
    await user.clear(searchInput2);
    await user.type(searchInput2, "Planchador");

    const freeTextBtn = within(dialog2).getByRole("button", {
      name: /Usar .*PLANCHADOR.* como producto libre/i,
    });
    await user.click(freeTextBtn);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Descripción ítem 1")).toHaveValue("PLANCHADOR");

    // Fill lowercase customer name and emit -> payload sends UPPERCASE description and customer name
    await user.clear(screen.getByLabelText("Precio S/ ítem 1"));
    await user.type(screen.getByLabelText("Precio S/ ítem 1"), "45.00");
    await user.type(screen.getByLabelText("Nombre / Razón social"), "maría peña");
    await user.click(screen.getByRole("button", { name: /Confirmar y emitir/i }));
    await user.click(screen.getByRole("button", { name: "Sí, emitir ahora" }));

    await waitFor(() => {
      expect(api.emitReceipt).toHaveBeenCalledTimes(1);
    });
    expect(api.emitReceipt).toHaveBeenCalledWith(
      "comp-hyca",
      expect.objectContaining({
        customer: expect.objectContaining({ legal_name: "MARÍA PEÑA" }),
        items: [
          expect.objectContaining({
            description: "PLANCHADOR",
            product_id: null,
          }),
        ],
      })
    );
  });
});

describe("CatalogView diacritic search and uppercase creation", () => {
  it("filters products without accents and uppercases canonical_name on create", async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    const onProductsChanged = vi.fn();

    render(
      <CatalogView
        api={api}
        companyId="comp-hyca"
        products={catalogProducts}
        loading={false}
        onProductsChanged={onProductsChanged}
      />
    );

    await user.type(screen.getByLabelText("Buscar producto"), "comoda");
    expect(screen.getByText("CÓMODA DE MELAMINA 1.20M CON ESPEJO")).toBeInTheDocument();
    expect(screen.queryByText("COLCHÓN CISNE 2 PLZ")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Producto/i }));
    await user.type(screen.getByLabelText("Nombre"), "sofá de tela");
    await user.type(screen.getByLabelText("Precio sugerido (S/)"), "750.00");
    await user.click(screen.getByRole("button", { name: "Guardar" }));

    await waitFor(() => {
      expect(api.createProduct).toHaveBeenCalledWith(
        "comp-hyca",
        expect.objectContaining({ canonical_name: "SOFÁ DE TELA" })
      );
    });
  });
});

describe("AppShell mobile company selector legibility", () => {
  it("displays clean trade_name without parenthetical RUC clutter", () => {
    render(
      <AppShell
        activeTab="emit"
        onSelectTab={vi.fn()}
        companies={[company]}
        selectedCompanyId={company.id}
        onSelectCompany={vi.fn()}
        onSignOut={vi.fn()}
      >
        <div>Body</div>
      </AppShell>
    );

    const select = screen.getByLabelText("Seleccionar empresa");
    const option = within(select).getByRole("option");
    expect(option).toHaveTextContent("INVERSIONES HYCA");
    expect(option.textContent).not.toContain("(20601234567)");
  });
});
