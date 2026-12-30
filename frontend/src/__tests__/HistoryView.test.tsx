import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { HistoryView } from "../components/HistoryView";
import { ReceiptDetailView } from "../components/ReceiptDetailView";
import type { SoliaApiClient } from "../lib/api";
import type { Receipt } from "../types/api";

function makeReceipt(overrides: Partial<Receipt>): Receipt {
  return {
    id: "rec-default",
    company_id: "comp-1",
    reference_receipt_id: null,
    document_type: "03",
    series: "B001",
    correlative: 1,
    document_number: "B001-1",
    sunat_filename: "20000000001-03-B001-1",
    issue_date: "2026-12-27",
    issue_time: "14:00:00",
    customer: {
      id_type: "1",
      id_number: "45678912",
      legal_name: "JUAN PÉREZ",
    },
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
    created_at: "2026-12-27T14:00:00Z",
    items: [],
    ...overrides,
  };
}

function makeFakeApi(): SoliaApiClient {
  return {
    checkHealth: vi.fn(),
    listCompanies: vi.fn(),
    listSeries: vi.fn(),
    listProducts: vi.fn(),
    createProduct: vi.fn(),
    updateProduct: vi.fn(),
    draftFromText: vi.fn(),
    lookupIdentity: vi.fn(),
    emitReceipt: vi.fn(),
    listReceipts: vi.fn(),
    getReceipt: vi.fn(),
    voidReceipt: vi.fn(),
    reconcileReceipt: vi.fn(),
    downloadReceiptPdf: vi.fn().mockResolvedValue({
      blob: new Blob(["%PDF-1.4"], { type: "application/pdf" }),
      filename: "NotaCredito-20000000001-BC01-1.pdf",
    }),
    downloadReceiptXml: vi.fn(),
    createShareLink: vi.fn(),
  };
}

describe("HistoryView exception-only badges and full-row click", () => {
  it("renders NO badge on normal ACCEPTED receipts and renders exception badges only for Pendiente, Rechazado, and Anulado", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();

    const normalAccepted = makeReceipt({
      id: "r-ok",
      document_number: "B001-10",
      status: "ACCEPTED",
      is_voided: false,
      payable_total: "150.00",
    });
    const pending = makeReceipt({
      id: "r-pending",
      document_number: "F001-5",
      document_type: "01",
      status: "PENDING_VERIFICATION",
      pdf_available: false,
    });
    const rejected = makeReceipt({
      id: "r-rejected",
      document_number: "F001-6",
      document_type: "01",
      status: "REJECTED",
      pdf_available: false,
    });
    const voided = makeReceipt({
      id: "r-voided",
      document_number: "B001-9",
      status: "ACCEPTED",
      is_voided: true,
      payable_total: "20.00",
    });

    render(
      <HistoryView
        receipts={[normalAccepted, pending, rejected, voided]}
        loading={false}
        error={null}
        onSelectReceipt={onSelect}
      />
    );

    // Rule #6: Normal ACCEPTED row has zero badges ("Aceptado" must never appear)
    expect(screen.queryByText(/Aceptado/i)).not.toBeInTheDocument();

    // Exception badges render strictly for exception states
    expect(screen.getByText("Pendiente")).toBeInTheDocument();
    expect(screen.getByText("Rechazado")).toBeInTheDocument();
    expect(screen.getByText("Anulado")).toBeInTheDocument();

    // Active receipt renders normal positive amount without line-through
    const normalRow = screen.getByRole("button", { name: /B001-10/i });
    const normalAmount = within(normalRow).getByText("S/ 150.00");
    expect(normalAmount).not.toHaveClass("line-through");
    expect(normalAmount).not.toHaveClass("text-rose-600");

    // Voided receipt renders struck-through muted amount
    const voidedRow = screen.getByRole("button", { name: /B001-9/i });
    const voidedAmount = within(voidedRow).getByText("S/ 20.00");
    expect(voidedAmount).toHaveClass("line-through", "text-slate-400");

    // Rule #8: Clicking anywhere on the full row selects that receipt
    await user.click(normalRow);
    expect(onSelect).toHaveBeenCalledWith(normalAccepted);
  });

  it("renders Credit Notes with Nota de crédito badge, referenced document number, and negative rose amount", () => {
    const voidedBoleta = makeReceipt({
      id: "r-b001-2",
      document_number: "B001-2",
      document_type: "03",
      payable_total: "20.00",
      is_voided: true,
      customer: { id_type: "1", id_number: "12345678", legal_name: "CAHUANA CABRERA" },
    });
    const creditNoteDirect = makeReceipt({
      id: "r-bc01-1",
      document_type: "07",
      series: "BC01",
      correlative: 1,
      document_number: "BC01-1",
      reference_receipt_id: "r-b001-2",
      reference_document_number: "B001-2",
      payable_total: "20.00",
      customer: { id_type: "1", id_number: "12345678", legal_name: "CAHUANA CABRERA" },
    });
    const creditNoteFallbackById = makeReceipt({
      id: "r-bc01-2",
      document_type: "07",
      series: "BC01",
      correlative: 2,
      document_number: "BC01-2",
      reference_receipt_id: "r-b001-2",
      reference_document_number: null,
      payable_total: "20.00",
      customer: { id_type: "1", id_number: "12345678", legal_name: "CAHUANA CABRERA" },
    });
    const creditNoteWithoutRef = makeReceipt({
      id: "r-fc01-1",
      document_type: "07",
      series: "FC01",
      correlative: 1,
      document_number: "FC01-1",
      reference_receipt_id: null,
      reference_document_number: null,
      payable_total: "50.00",
      customer: { id_type: "6", id_number: "20601234567", legal_name: "CLIENTE EMPRESA" },
    });

    render(
      <HistoryView
        receipts={[creditNoteDirect, creditNoteFallbackById, creditNoteWithoutRef, voidedBoleta]}
        loading={false}
        error={null}
        onSelectReceipt={vi.fn()}
      />
    );

    // Direct reference_document_number
    const cnRow = screen.getByRole("button", { name: /BC01-1/i });
    expect(within(cnRow).getByText("Nota de crédito")).toBeInTheDocument();
    expect(within(cnRow).getByText(/Anula B001-2 · CAHUANA CABRERA/)).toBeInTheDocument();
    const cnAmount = within(cnRow).getByText("-S/ 20.00");
    expect(cnAmount).toHaveClass("text-rose-600");

    // Fallback resolution via reference_receipt_id against loaded receipts
    const fallbackRow = screen.getByRole("button", { name: /BC01-2/i });
    expect(within(fallbackRow).getByText(/Anula B001-2 · CAHUANA CABRERA/)).toBeInTheDocument();

    // Missing reference renders customer name cleanly without broken text
    const noRefRow = screen.getByRole("button", { name: /FC01-1/i });
    expect(within(noRefRow).getByText(/CLIENTE EMPRESA/)).toBeInTheDocument();
    expect(within(noRefRow).queryByText(/Anula /)).not.toBeInTheDocument();
    expect(within(noRefRow).getByText("-S/ 50.00")).toHaveClass("text-rose-600");

    // Original voided Boleta shows Anulado badge and struck-through amount
    const origRow = screen.getByRole("button", { name: /^B001-2\b/i });
    expect(within(origRow).getByText("Anulado")).toBeInTheDocument();
    expect(within(origRow).getByText("S/ 20.00")).toHaveClass("line-through", "text-slate-400");
  });
});

describe("ReceiptDetailView Credit Note visual clarity", () => {
  it("displays NOTA DE CRÉDITO badge, Modifica reference, and negative total in UI", () => {
    const creditNote = makeReceipt({
      id: "r-bc01-1",
      document_type: "07",
      series: "BC01",
      correlative: 1,
      document_number: "BC01-1",
      reference_document_number: "B001-2",
      op_gravada: "16.95",
      total_igv: "3.05",
      payable_total: "20.00",
    });

    render(
      <ReceiptDetailView
        api={makeFakeApi()}
        receipt={creditNote}
        onBack={vi.fn()}
        onReceiptUpdated={vi.fn()}
        onCreditNoteCreated={vi.fn()}
      />
    );

    const badge = screen.getByText("NOTA DE CRÉDITO");
    expect(badge).toHaveClass("bg-rose-50", "text-rose-700");
    expect(screen.getByText("Modifica: B001-2")).toBeInTheDocument();
    expect(screen.getByText("-S/ 20.00")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Anular" })).not.toBeInTheDocument();
  });
});
