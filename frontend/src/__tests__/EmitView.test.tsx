import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { EmitView } from "../components/EmitView";
import {
  buildFallbackPdfFilename,
  extractFilenameFromDisposition,
  type SoliaApiClient,
} from "../lib/api";
import type { Company, DocumentSeries, Product, Receipt } from "../types/api";

const mockCompany: Company = {
  id: "comp-1",
  ruc: "20000000001",
  legal_name: "INVERSIONES HYCA C & H S.A.C.",
  trade_name: "COMERCIAL PIERO (BETA)",
  ubigeo: "150142",
  address: "AV. EL SOL 1450",
  department: "LIMA",
  province: "LIMA",
  district: "VILLA EL SALVADOR",
  address_type_code: "0000",
  sunat_env: "beta",
  sol_user: "MODDATOS",
  is_active: true,
};

const mockSeries: DocumentSeries[] = [
  {
    id: "ser-1",
    company_id: "comp-1",
    document_type: "03",
    series: "B001",
    current_correlative: 0,
    is_active: true,
  },
  {
    id: "ser-2",
    company_id: "comp-1",
    document_type: "01",
    series: "F001",
    current_correlative: 0,
    is_active: true,
  },
];

const mockProducts: Product[] = [
  {
    id: "prod-chair",
    company_id: "comp-1",
    canonical_name: "SILLA DE METAL",
    category: "Sillas",
    suggested_price: "55.00",
    min_price: "48.00",
    is_active: true,
  },
];

const mockAcceptedReceipt: Receipt = {
  id: "rec-1",
  company_id: "comp-1",
  reference_receipt_id: null,
  document_type: "03",
  series: "B001",
  correlative: 1,
  document_number: "B001-1",
  sunat_filename: "20000000001-03-B001-1",
  issue_date: "2026-12-27",
  issue_time: "23:30:00",
  customer: {
    id_type: "1",
    id_number: "45678912",
    legal_name: "JUAN PÉREZ GARCÍA",
  },
  currency: "PEN",
  igv_rate: "0.18",
  op_gravada: "76.27",
  total_igv: "13.73",
  payable_total: "90.00",
  status: "ACCEPTED",
  digest_value: "DIGEST==",
  sunat_code: "0",
  sunat_description: "La Boleta numero B001-1, ha sido aceptada",
  sunat_notes: [],
  reference_document_number: null,
  credit_note_reason_code: null,
  credit_note_reason_description: null,
  pdf_available: true,
  is_voided: false,
  created_at: "2026-12-27T23:30:00Z",
  items: [],
};

function makeFakeApi(): SoliaApiClient {
  return {
    checkHealth: vi.fn().mockResolvedValue(undefined),
    listCompanies: vi.fn(),
    listSeries: vi.fn(),
    listProducts: vi.fn(),
    createProduct: vi.fn(),
    updateProduct: vi.fn(),
    draftFromText: vi.fn().mockResolvedValue({
      document_type: "03",
      suggested_series: "B001",
      customer: {
        id_type: "1",
        id_number: "45678912",
        legal_name: "JUAN PÉREZ GARCÍA",
        lookup_source: "local_cache",
      },
      items: [
        {
          description: "SILLA DE METAL",
          quantity: "2",
          unit_price: "45.00",
          igv_included: true,
          matched_product_id: "prod-chair",
          suggested_new_product: false,
          suggested_category: null,
        },
      ],
      totals: {
        currency: "PEN",
        igv_rate: "0.18",
        op_gravada: "76.27",
        total_igv: "13.73",
        payable_total: "90.00",
        items: [],
      },
      price_warnings: [],
      missing_fields: [],
      needs_clarification: false,
      clarification_question: null,
      whatsapp_phone: "987654321",
      ready_to_emit: true,
    }),
    lookupIdentity: vi.fn(),
    emitReceipt: vi.fn().mockResolvedValue({
      receipt: mockAcceptedReceipt,
      warnings: [],
    }),
    listReceipts: vi.fn(),
    getReceipt: vi.fn(),
    voidReceipt: vi.fn(),
    reconcileReceipt: vi.fn(),
    downloadReceiptPdf: vi.fn().mockResolvedValue({
      blob: new Blob(["%PDF-1.4"], { type: "application/pdf" }),
      filename: "Boleta-20000000001-B001-1.pdf",
    }),
    downloadReceiptXml: vi.fn(),
    createShareLink: vi.fn().mockResolvedValue({
      pdf_url: "http://127.0.0.1:8000/api/v1/public/receipts/tok/pdf",
      expires_at: "2027-01-03T00:00:00Z",
      wa_me_url: "https://wa.me/51987654321?text=test",
    }),
  };
}

describe("EmitView HITL flow", () => {
  it("populates editable HITL draft from AI, shows non-blocking Bajo mínimo badge, and unlocks PDF + WhatsApp after ACCEPTED", async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    const onReceiptIssued = vi.fn();

    render(
      <EmitView
        api={api}
        company={mockCompany}
        seriesList={mockSeries}
        products={mockProducts}
        onReceiptIssued={onReceiptIssued}
      />
    );

    const textarea = screen.getByPlaceholderText(/Boleta por 1 cómoda/i);
    await user.type(textarea, "Boleta DNI 45678912 por 2 sillas a 45 soles");
    await user.click(screen.getByRole("button", { name: "Armar borrador" }));

    // HITL editable card populates with minimalist micro-labels and non-blocking Bajo mínimo badge
    expect(await screen.findByText("Bajo mínimo")).toBeInTheDocument();
    expect(screen.getByText("Nombre / Razón social")).toBeInTheDocument();
    expect(screen.getByText("Cant.")).toBeInTheDocument();
    expect(screen.getByText("Precio unit. (S/)")).toBeInTheDocument();
    expect(screen.getByDisplayValue("JUAN PÉREZ GARCÍA")).toBeInTheDocument();
    expect(screen.getByDisplayValue("SILLA DE METAL")).toBeInTheDocument();

    // Soft warning must NOT block emission
    await user.click(screen.getByRole("button", { name: /Confirmar y emitir/i }));

    await waitFor(() => {
      expect(api.emitReceipt).toHaveBeenCalledTimes(1);
    });
    expect(onReceiptIssued).toHaveBeenCalledWith(mockAcceptedReceipt);

    // Issued success screen exposes A4 PDF download and 1-tap WhatsApp share
    expect(await screen.findByText("B001-1")).toBeInTheDocument();
    const downloadBtn = screen.getByRole("button", { name: /Descargar PDF/i });
    expect(downloadBtn).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Enviar por WhatsApp/i })).toBeInTheDocument();

    // Clicking Descargar PDF uses <a download="Boleta-20000000001-B001-1.pdf">
    const originalCreateObjectURL = URL.createObjectURL;
    const originalRevokeObjectURL = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn().mockReturnValue("blob:http://localhost/test-pdf");
    URL.revokeObjectURL = vi.fn();
    const anchor = document.createElement("a");
    const clickSpy = vi.spyOn(anchor, "click").mockImplementation(() => {});
    const originalCreateElement = document.createElement.bind(document);
    const createElementSpy = vi
      .spyOn(document, "createElement")
      .mockImplementation((tagName: string) =>
        tagName.toLowerCase() === "a" ? anchor : originalCreateElement(tagName)
      );

    try {
      await user.click(downloadBtn);
      await waitFor(() => {
        expect(api.downloadReceiptPdf).toHaveBeenCalledWith("rec-1");
      });
      expect(anchor.download).toBe("Boleta-20000000001-B001-1.pdf");
      expect(clickSpy).toHaveBeenCalledTimes(1);
    } finally {
      createElementSpy.mockRestore();
      URL.createObjectURL = originalCreateObjectURL;
      URL.revokeObjectURL = originalRevokeObjectURL;
    }
  });

  it("enforces mandatory DNI rule for Boleta >= S/ 700.00 before calling emitReceipt", async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();

    render(
      <EmitView
        api={api}
        company={mockCompany}
        seriesList={mockSeries}
        products={mockProducts}
        onReceiptIssued={vi.fn()}
      />
    );

    await user.click(screen.getByRole("button", { name: "Nueva boleta" }));
    await user.type(screen.getByLabelText("Descripción ítem 1"), "JUEGO DE SALA");
    await user.type(screen.getByLabelText("Precio S/ ítem 1"), "750.00");

    expect(
      screen.getByText(/Boleta desde S\/ 700\.00 requiere DNI o RUC y nombre\./i)
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Confirmar y emitir/i }));

    expect(api.emitReceipt).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(
      /Boleta desde S\/ 700\.00 requiere DNI o RUC y nombre\./i
    );
  });
});

describe("PDF filename helpers", () => {
  it("extracts readable filenames from Content-Disposition headers and builds clean fallbacks", () => {
    expect(
      extractFilenameFromDisposition('attachment; filename="Boleta-20000000001-B001-1.pdf"')
    ).toBe("Boleta-20000000001-B001-1.pdf");
    expect(
      extractFilenameFromDisposition("attachment; filename=Factura-20000000001-F001-5.pdf")
    ).toBe("Factura-20000000001-F001-5.pdf");
    expect(extractFilenameFromDisposition(null)).toBeNull();

    expect(buildFallbackPdfFilename(mockAcceptedReceipt)).toBe("Boleta-20000000001-B001-1.pdf");
    expect(
      buildFallbackPdfFilename({
        ...mockAcceptedReceipt,
        document_type: "01",
        series: "F001",
        correlative: 7,
        sunat_filename: "20000000001-01-F001-7",
      })
    ).toBe("Factura-20000000001-F001-7.pdf");
    expect(
      buildFallbackPdfFilename({
        ...mockAcceptedReceipt,
        document_type: "07",
        series: "BC01",
        correlative: 2,
        sunat_filename: "20000000001-07-BC01-2",
      })
    ).toBe("NotaCredito-20000000001-BC01-2.pdf");
  });
});
