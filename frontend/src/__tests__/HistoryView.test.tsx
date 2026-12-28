import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { HistoryView } from "../components/HistoryView";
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

describe("HistoryView exception-only badges and full-row click", () => {
  it("renders NO badge on normal ACCEPTED receipts and renders exception badges only for Pendiente, Rechazado, and Anulado", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();

    const normalAccepted = makeReceipt({
      id: "r-ok",
      document_number: "B001-10",
      status: "ACCEPTED",
      is_voided: false,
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

    // Rule #8: Clicking anywhere on the full row selects that receipt
    await user.click(screen.getByRole("button", { name: /B001-10/i }));
    expect(onSelect).toHaveBeenCalledWith(normalAccepted);
  });
});
