import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { EmitView } from "../components/EmitView";
import {
  ReceiptPreviewModal,
  type ReceiptPreviewData,
} from "../components/ReceiptPreviewModal";
import type { SoliaApiClient } from "../lib/api";
import type { Company, DocumentSeries, Receipt } from "../types/api";

const hycaCompany: Company = {
  id: "comp-hyca",
  ruc: "20613538918",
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
    current_correlative: 2,
    is_active: true,
  },
  {
    id: "ser-f001",
    company_id: "comp-hyca",
    document_type: "01",
    series: "F001",
    current_correlative: 1,
    is_active: true,
  },
];

const acceptedReceipt: Receipt = {
  id: "rec-50",
  company_id: "comp-hyca",
  reference_receipt_id: null,
  document_type: "03",
  series: "B001",
  correlative: 3,
  document_number: "B001-3",
  sunat_filename: "20613538918-03-B001-3",
  issue_date: "2026-12-30",
  issue_time: "17:30:00",
  customer: { id_type: "-", id_number: "-", legal_name: "CLIENTE VARIOS" },
  currency: "PEN",
  igv_rate: "0.18",
  op_gravada: "127.12",
  total_igv: "22.88",
  payable_total: "150.00",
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
  created_at: "2026-12-30T22:30:00Z",
  items: [],
};

function makeFakeApi(emitImpl?: SoliaApiClient["emitReceipt"]): SoliaApiClient {
  return {
    checkHealth: vi.fn().mockResolvedValue(undefined),
    listCompanies: vi.fn(),
    listSeries: vi.fn(),
    listProducts: vi.fn(),
    createProduct: vi.fn(),
    updateProduct: vi.fn(),
    draftFromText: vi.fn(),
    lookupIdentity: vi.fn(),
    emitReceipt:
      emitImpl ?? vi.fn().mockResolvedValue({ receipt: acceptedReceipt, warnings: [] }),
    listReceipts: vi.fn(),
    getReceipt: vi.fn(),
    voidReceipt: vi.fn(),
    reconcileReceipt: vi.fn(),
    downloadReceiptPdf: vi.fn().mockResolvedValue({
      blob: new Blob(["%PDF-1.4"], { type: "application/pdf" }),
      filename: "Boleta-20613538918-B001-3.pdf",
    }),
    downloadReceiptXml: vi.fn(),
    createShareLink: vi.fn(),
  };
}

const sampleFacturaPreview: ReceiptPreviewData = {
  documentType: "01",
  series: "F001",
  issueDateLabel: "30/12/2026",
  customer: {
    idType: "6",
    idNumber: "20601234567",
    legalName: "CLIENTE EMPRESA S.A.C.",
  },
  items: [
    {
      description: "ESCRITORIO DE MELAMINA",
      quantity: "2",
      unitPrice: "150.00",
      igvIncluded: true,
      subtotalCents: 30000,
    },
  ],
  totals: {
    opGravadaCents: 25424,
    igvCents: 4576,
    payableTotalCents: 30000,
  },
};

describe("ReceiptPreviewModal standalone behavior", () => {
  it("blocks Escape and backdrop close while emitting, and allows closing when idle", () => {
    const onCancel = vi.fn();
    const onConfirm = vi.fn();

    const { rerender } = render(
      <ReceiptPreviewModal
        isOpen={true}
        company={hycaCompany}
        preview={sampleFacturaPreview}
        emitting={true}
        error={null}
        onConfirm={onConfirm}
        onCancel={onCancel}
      />
    );

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("VISTA PREVIA · AÚN NO EMITIDO")).toBeInTheDocument();
    expect(
      within(dialog).getByText("¿Estás seguro de emitir esta FACTURA?")
    ).toBeInTheDocument();
    expect(within(dialog).getByText("FACTURA ELECTRÓNICA")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Volver a editar" })).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: /Emitiendo\.\.\./i })).toBeDisabled();

    // Escape and backdrop click are ignored while emitting
    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.click(dialog);
    expect(onCancel).not.toHaveBeenCalled();

    // When idle, Escape closes cleanly
    rerender(
      <ReceiptPreviewModal
        isOpen={true}
        company={hycaCompany}
        preview={sampleFacturaPreview}
        emitting={false}
        error={null}
        onConfirm={onConfirm}
        onCancel={onCancel}
      />
    );

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});

describe("EmitView preview confirmation flow", () => {
  it("opens preview modal without calling POST /receipts, cancels cleanly on Volver a editar, and submits strictly once on Sí, emitir ahora", async () => {
    const user = userEvent.setup();

    let resolveEmit!: (value: { receipt: Receipt; warnings: [] }) => void;
    const emitMock = vi.fn().mockImplementation(
      () =>
        new Promise<{ receipt: Receipt; warnings: [] }>((resolve) => {
          resolveEmit = resolve;
        })
    );
    const api = makeFakeApi(emitMock);
    const onReceiptIssued = vi.fn();

    render(
      <EmitView
        api={api}
        company={hycaCompany}
        seriesList={seriesList}
        products={[]}
        onReceiptIssued={onReceiptIssued}
      />
    );

    await user.type(screen.getByLabelText("Descripción ítem 1"), "Velador de melamina");
    await user.clear(screen.getByLabelText("Precio S/ ítem 1"));
    await user.type(screen.getByLabelText("Precio S/ ítem 1"), "150.00");

    // Step 1: Click primary CTA -> opens instant preview modal WITHOUT calling POST /receipts
    await user.click(screen.getByRole("button", { name: /Confirmar y emitir/i }));
    expect(emitMock).not.toHaveBeenCalled();

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("VISTA PREVIA · AÚN NO EMITIDO")).toBeInTheDocument();
    expect(
      within(dialog).getByText("¿Estás seguro de emitir esta BOLETA?")
    ).toBeInTheDocument();
    expect(within(dialog).getByText("INVERSIONES HYCA")).toBeInTheDocument();
    expect(within(dialog).getByText("RUC: 20613538918")).toBeInTheDocument();
    expect(within(dialog).getByText("BOLETA DE VENTA ELECTRÓNICA")).toBeInTheDocument();
    expect(within(dialog).getByText("CLIENTE VARIOS")).toBeInTheDocument();
    expect(within(dialog).getByText("VELADOR DE MELAMINA")).toBeInTheDocument();
    expect(within(dialog).getAllByText("S/ 150.00").length).toBeGreaterThanOrEqual(2);

    // Step 2: Click "Volver a editar" -> closes modal and NEVER emits
    await user.click(within(dialog).getByRole("button", { name: "Volver a editar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(emitMock).not.toHaveBeenCalled();

    // Step 3: Re-open modal and click "Sí, emitir ahora" twice -> calls POST /receipts strictly ONCE
    await user.click(screen.getByRole("button", { name: /Confirmar y emitir/i }));
    const dialog2 = screen.getByRole("dialog");
    const confirmBtn = within(dialog2).getByRole("button", { name: "Sí, emitir ahora" });
    expect(confirmBtn).toHaveClass("bg-blue-600");

    fireEvent.click(confirmBtn);
    fireEvent.click(confirmBtn);

    expect(emitMock).toHaveBeenCalledTimes(1);
    expect(within(dialog2).getByRole("button", { name: /Emitiendo\.\.\./i })).toBeDisabled();
    expect(within(dialog2).getByRole("button", { name: "Volver a editar" })).toBeDisabled();

    resolveEmit({ receipt: acceptedReceipt, warnings: [] });

    await waitFor(() => {
      expect(onReceiptIssued).toHaveBeenCalledWith(acceptedReceipt);
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(await screen.findByText("B001-3")).toBeInTheDocument();
  });
});
