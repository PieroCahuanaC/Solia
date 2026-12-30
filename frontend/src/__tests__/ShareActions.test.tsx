import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ShareActions } from "../components/ShareActions";
import type { SoliaApiClient } from "../lib/api";
import { READ_NETWORK_ERROR_MESSAGE } from "../lib/errors";
import {
  buildCustomerPdfFilename,
  clearPdfBlobCache,
} from "../lib/pdfShare";
import type { Receipt } from "../types/api";

const boletaReceipt: Receipt = {
  id: "rec-boleta-1",
  company_id: "comp-hyca",
  reference_receipt_id: null,
  document_type: "03",
  series: "B001",
  correlative: 1,
  document_number: "B001-1",
  sunat_filename: "20601111111-03-B001-1",
  issue_date: "2026-12-30",
  issue_time: "16:40:00",
  customer: {
    id_type: "1",
    id_number: "45678912",
    legal_name: "JUAN PÉREZ GARCÍA",
  },
  currency: "PEN",
  igv_rate: "0.18",
  op_gravada: "127.12",
  total_igv: "22.88",
  payable_total: "150.00",
  status: "ACCEPTED",
  digest_value: "DIGEST==",
  sunat_code: "0",
  sunat_description: "Aceptada",
  sunat_notes: [],
  reference_document_number: null,
  credit_note_reason_code: null,
  credit_note_reason_description: null,
  pdf_available: true,
  is_voided: false,
  created_at: "2026-12-30T21:40:00Z",
  items: [],
};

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
      blob: new Blob(["%PDF-1.4 mock"], { type: "application/pdf" }),
      filename: "Boleta-20601111111-B001-1.pdf",
    }),
    downloadReceiptXml: vi.fn(),
    createShareLink: vi.fn(),
  };
}

function setNavigatorShare(
  shareImpl: ((data?: ShareData) => Promise<void>) | undefined,
  canShareImpl: ((data?: ShareData) => boolean) | undefined
): void {
  Object.defineProperty(navigator, "share", {
    configurable: true,
    writable: true,
    value: shareImpl,
  });
  Object.defineProperty(navigator, "canShare", {
    configurable: true,
    writable: true,
    value: canShareImpl,
  });
}

function mockAnchorDownload(): { anchor: HTMLAnchorElement; clickSpy: ReturnType<typeof vi.spyOn>; restore: () => void } {
  const originalCreateObjectURL = URL.createObjectURL;
  const originalRevokeObjectURL = URL.revokeObjectURL;
  URL.createObjectURL = vi.fn().mockReturnValue("blob:http://localhost/pdf");
  URL.revokeObjectURL = vi.fn();

  const anchor = document.createElement("a");
  const clickSpy = vi.spyOn(anchor, "click").mockImplementation(() => {});
  const originalCreateElement = document.createElement.bind(document);
  const createElementSpy = vi
    .spyOn(document, "createElement")
    .mockImplementation((tagName: string) =>
      tagName.toLowerCase() === "a" ? anchor : originalCreateElement(tagName)
    );

  return {
    anchor,
    clickSpy,
    restore: () => {
      createElementSpy.mockRestore();
      URL.createObjectURL = originalCreateObjectURL;
      URL.revokeObjectURL = originalRevokeObjectURL;
    },
  };
}

beforeEach(() => {
  clearPdfBlobCache();
  setNavigatorShare(undefined, undefined);
});

afterEach(() => {
  clearPdfBlobCache();
  vi.restoreAllMocks();
});

describe("Customer PDF filenames", () => {
  it("generates clean Boleta, Factura, and Comprobante filenames", () => {
    expect(buildCustomerPdfFilename(boletaReceipt)).toBe("Boleta-B001-1.pdf");
    expect(
      buildCustomerPdfFilename({ document_type: "01", series: "F001", correlative: 5 })
    ).toBe("Factura-F001-5.pdf");
    expect(
      buildCustomerPdfFilename({ document_type: "07", series: "BC01", correlative: 2 })
    ).toBe("Comprobante-BC01-2.pdf");
  });
});

describe("ShareActions Web Share API PDF delivery", () => {
  it("preloads PDF, shares File via navigator.share without any URL, and reuses cache for download", async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    const shareMock = vi.fn().mockResolvedValue(undefined);
    const canShareMock = vi.fn().mockReturnValue(true);
    setNavigatorShare(shareMock, canShareMock);

    render(<ShareActions api={api} receipt={boletaReceipt} />);

    // Copy link button must be gone
    expect(screen.queryByRole("button", { name: /Copiar enlace/i })).not.toBeInTheDocument();

    // Background preload runs on mount
    await waitFor(() => {
      expect(api.downloadReceiptPdf).toHaveBeenCalledTimes(1);
    });

    await user.click(screen.getByRole("button", { name: /Compartir PDF/i }));

    await waitFor(() => {
      expect(shareMock).toHaveBeenCalledTimes(1);
    });

    const sharePayload = shareMock.mock.calls[0]?.[0] as ShareData;
    expect(sharePayload.url).toBeUndefined();
    expect(sharePayload.title).toBe("Comprobante B001-1");
    expect(sharePayload.text).toBe("Adjunto tu comprobante electrónico B001-1.");
    expect(sharePayload.text).not.toMatch(/http|onrender|public\/receipts/i);
    expect(sharePayload.files).toHaveLength(1);
    const sharedFile = sharePayload.files?.[0];
    expect(sharedFile?.name).toBe("Boleta-B001-1.pdf");
    expect(sharedFile?.type).toBe("application/pdf");

    // Clicking Descargar PDF reuses the cached Blob (still only 1 HTTP call!)
    const dl = mockAnchorDownload();
    try {
      await user.click(screen.getByRole("button", { name: "Descargar PDF" }));
      expect(dl.anchor.download).toBe("Boleta-B001-1.pdf");
      expect(dl.clickSpy).toHaveBeenCalledTimes(1);
    } finally {
      dl.restore();
    }

    expect(api.downloadReceiptPdf).toHaveBeenCalledTimes(1);
    expect(api.createShareLink).not.toHaveBeenCalled();
  });

  it("ignores AbortError silently when the user closes the native Android share sheet", async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    const shareMock = vi
      .fn()
      .mockRejectedValue(new DOMException("Share canceled", "AbortError"));
    setNavigatorShare(shareMock, vi.fn().mockReturnValue(true));

    render(<ShareActions api={api} receipt={boletaReceipt} />);
    await waitFor(() => expect(api.downloadReceiptPdf).toHaveBeenCalledTimes(1));

    await user.click(screen.getByRole("button", { name: /Compartir PDF/i }));

    await waitFor(() => expect(shareMock).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("handles NotAllowedError cleanly by keeping PDF cached and prompting to tap again", async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    const shareMock = vi
      .fn()
      .mockRejectedValueOnce(new DOMException("Gesture expired", "NotAllowedError"))
      .mockResolvedValueOnce(undefined);
    setNavigatorShare(shareMock, vi.fn().mockReturnValue(true));

    render(<ShareActions api={api} receipt={boletaReceipt} />);
    await waitFor(() => expect(api.downloadReceiptPdf).toHaveBeenCalledTimes(1));

    await user.click(screen.getByRole("button", { name: /Compartir PDF/i }));

    const notice = await screen.findByRole("status");
    expect(notice).toHaveTextContent(
      "PDF listo. Toca 'Compartir PDF' nuevamente para enviarlo."
    );
    expect(notice.textContent).not.toMatch(/NotAllowedError|Gesture/i);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    // Second tap shares immediately from memory cache without re-fetching
    await user.click(screen.getByRole("button", { name: /Compartir PDF/i }));
    await waitFor(() => expect(shareMock).toHaveBeenCalledTimes(2));
    expect(api.downloadReceiptPdf).toHaveBeenCalledTimes(1);
  });

  it("falls back to direct PDF download with WhatsApp Web notice on desktop browsers without canShare", async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    setNavigatorShare(undefined, undefined);

    render(<ShareActions api={api} receipt={boletaReceipt} />);
    await waitFor(() => expect(api.downloadReceiptPdf).toHaveBeenCalledTimes(1));

    const dl = mockAnchorDownload();
    try {
      await user.click(screen.getByRole("button", { name: /Compartir PDF/i }));

      expect(dl.anchor.download).toBe("Boleta-B001-1.pdf");
      expect(dl.clickSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByRole("status")).toHaveTextContent(
        "PDF descargado. Adjúntalo directamente en WhatsApp Web."
      );
    } finally {
      dl.restore();
    }
  });

  it("opens wa.me chat WITHOUT any URL via the collapsible unsaved-number section", async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);

    render(<ShareActions api={api} receipt={boletaReceipt} />);
    await waitFor(() => expect(api.downloadReceiptPdf).toHaveBeenCalledTimes(1));

    // Collapsible section exists and opens cleanly
    const summary = screen.getByText("¿Número no guardado en WhatsApp?");
    const details = summary.closest("details");
    expect(details).not.toBeNull();
    expect(details).not.toHaveAttribute("open");

    await user.click(summary);
    await user.type(screen.getByLabelText("Celular WhatsApp"), "987654321");

    const dl = mockAnchorDownload();
    try {
      await user.click(screen.getByRole("button", { name: /Descargar PDF y abrir chat/i }));

      await waitFor(() => expect(openSpy).toHaveBeenCalledTimes(1));
      expect(dl.anchor.download).toBe("Boleta-B001-1.pdf");
      expect(dl.clickSpy).toHaveBeenCalledTimes(1);

      const openedUrl = String(openSpy.mock.calls[0]?.[0] ?? "");
      expect(openedUrl).toMatch(/^https:\/\/wa\.me\/51987654321\?text=/);
      const decodedText = decodeURIComponent(openedUrl.split("?text=")[1] ?? "");
      expect(decodedText).toBe("Hola, te adjunto tu comprobante electrónico B001-1.");
      expect(decodedText).not.toMatch(/http|onrender|public\/receipts/i);
      expect(api.createShareLink).not.toHaveBeenCalled();
    } finally {
      dl.restore();
    }
  });

  it("shows friendly Spanish message instead of Failed to fetch if PDF download fails", async () => {
    const user = userEvent.setup();
    const api = makeFakeApi();
    (api.downloadReceiptPdf as ReturnType<typeof vi.fn>).mockRejectedValue(
      new TypeError("Failed to fetch")
    );

    render(<ShareActions api={api} receipt={boletaReceipt} />);

    await user.click(screen.getByRole("button", { name: "Descargar PDF" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(READ_NETWORK_ERROR_MESSAGE);
    expect(alert.textContent).not.toMatch(/failed to fetch/i);
  });
});
