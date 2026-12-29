import { ArrowLeft, Mic, MicOff, Plus, Search, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import type { SoliaApiClient } from "../lib/api";
import {
  BOLETA_DNI_THRESHOLD_CENTS,
  centsToDecimalString,
  computePreviewTotals,
  formatCents,
  formatDecimalString,
  parseQuantityMilli,
  parseToCents,
} from "../lib/money";
import { normalizeSearchText, toUpperSpanish } from "../lib/text";
import type {
  Company,
  CustomerIdType,
  DocumentSeries,
  EmitLineItemPayload,
  Product,
  Receipt,
} from "../types/api";
import { ProductPickerModal } from "./ProductPickerModal";
import { ShareActions } from "./ShareActions";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  readonly length: number;
  [index: number]: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  readonly results: {
    readonly length: number;
    [index: number]: SpeechRecognitionResultLike;
  };
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
}

type SpeechRecognitionConstructor = new () => SpeechRecognitionLike;

function getSpeechRecognitionConstructor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") {
    return null;
  }
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionConstructor;
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  };
  return win.SpeechRecognition ?? win.webkitSpeechRecognition ?? null;
}

interface EditableLine {
  key: string;
  description: string;
  quantity: string;
  unitPrice: string;
  igvIncluded: boolean;
  productId: string | null;
  minPrice: string | null;
}

interface EmitViewProps {
  api: SoliaApiClient;
  company: Company;
  seriesList: DocumentSeries[];
  products: Product[];
  onReceiptIssued: (receipt: Receipt) => void;
}

type Stage = "home" | "draft" | "success";

function makeLine(overrides: Partial<EditableLine> = {}): EditableLine {
  return {
    key: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    description: "",
    quantity: "1",
    unitPrice: "",
    igvIncluded: true,
    productId: null,
    minPrice: null,
    ...overrides,
  };
}

export function EmitView({
  api,
  company,
  seriesList,
  products,
  onReceiptIssued,
}: EmitViewProps) {
  const [stage, setStage] = useState<Stage>("home");

  // Home AI prompt state
  const [promptText, setPromptText] = useState("");
  const [drafting, setDrafting] = useState(false);
  const [homeError, setHomeError] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const speechSupported = useMemo(() => getSpeechRecognitionConstructor() !== null, []);

  // Draft HITL state
  const [docType, setDocType] = useState<"01" | "03">("03");
  const [customerIdType, setCustomerIdType] = useState<CustomerIdType>("1");
  const [customerIdNumber, setCustomerIdNumber] = useState("");
  const [customerName, setCustomerName] = useState("");
  const [lookingUpCustomer, setLookingUpCustomer] = useState(false);
  const [lookupHint, setLookupHint] = useState<string | null>(null);
  const [lines, setLines] = useState<EditableLine[]>([makeLine()]);
  const [pickerLineIndex, setPickerLineIndex] = useState<number | null>(null);
  const [comboTarget, setComboTarget] = useState("");
  const [clarificationQuestion, setClarificationQuestion] = useState<string | null>(null);
  const [draftPhone, setDraftPhone] = useState("");
  const [emitting, setEmitting] = useState(false);
  const [draftError, setDraftError] = useState<string | null>(null);

  // Issued result state
  const [issuedReceipt, setIssuedReceipt] = useState<Receipt | null>(null);

  const lastLookedUpRef = useRef<string>("");

  const productById = useMemo(
    () => new Map(products.map((product) => [product.id, product])),
    [products]
  );

  const productByName = useMemo(
    () =>
      new Map(
        products.map((product) => [normalizeSearchText(product.canonical_name), product])
      ),
    [products]
  );

  const activeSeries = useMemo(() => {
    const match = seriesList.find((s) => s.is_active && s.document_type === docType);
    return match ? match.series : docType === "01" ? "F001" : "B001";
  }, [seriesList, docType]);

  const totals = useMemo(() => computePreviewTotals(lines), [lines]);

  const requiresCustomerId =
    docType === "01" ||
    (docType === "03" && totals.payableTotalCents >= BOLETA_DNI_THRESHOLD_CENTS);

  // Cleanup speech recognition on unmount
  useEffect(() => {
    return () => {
      recognitionRef.current?.stop();
    };
  }, []);

  // Auto-lookup DNI (8 digits) or RUC (11 digits) when user finishes typing
  useEffect(() => {
    if (stage !== "draft") {
      return;
    }
    const digits = customerIdNumber.replace(/\D/g, "");
    const targetLen = customerIdType === "6" ? 11 : customerIdType === "1" ? 8 : 0;
    if (targetLen === 0 || digits.length !== targetLen) {
      return;
    }
    const lookupKey = `${company.id}:${customerIdType}:${digits}`;
    if (lastLookedUpRef.current === lookupKey || customerName.trim().length > 0) {
      return;
    }
    lastLookedUpRef.current = lookupKey;
    void runIdentityLookup(customerIdType, digits);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [customerIdNumber, customerIdType, stage, company.id]);

  async function runIdentityLookup(idType: CustomerIdType, rawNumber: string) {
    const digits = rawNumber.replace(/\D/g, "");
    const expectedLen = idType === "6" ? 11 : 8;
    if (digits.length !== expectedLen) {
      setLookupHint(
        idType === "6" ? "El RUC debe tener 11 dígitos." : "El DNI debe tener 8 dígitos."
      );
      return;
    }
    setLookingUpCustomer(true);
    setLookupHint(null);
    try {
      const result = await api.lookupIdentity(company.id, idType, digits);
      if (result.found && result.legal_name) {
        setCustomerName(result.legal_name);
      } else {
        setLookupHint("No encontrado. Ingrésalo manualmente.");
      }
    } catch {
      setLookupHint("No se pudo consultar. Ingrésalo manualmente.");
    } finally {
      setLookingUpCustomer(false);
    }
  }

  function toggleVoiceInput() {
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }
    const Ctor = getSpeechRecognitionConstructor();
    if (!Ctor) {
      return;
    }
    const recognition = new Ctor();
    recognition.lang = "es-PE";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onresult = (event) => {
      const transcript = event.results[0]?.[0]?.transcript ?? "";
      if (transcript.trim()) {
        setPromptText((prev) => (prev.trim() ? `${prev.trim()} ${transcript.trim()}` : transcript.trim()));
      }
    };
    recognition.onerror = () => setListening(false);
    recognition.onend = () => setListening(false);
    recognitionRef.current = recognition;
    setListening(true);
    recognition.start();
  }

  function openManualDraft(type: "01" | "03") {
    setHomeError(null);
    setDraftError(null);
    setClarificationQuestion(null);
    setLookupHint(null);
    lastLookedUpRef.current = "";
    setDocType(type);
    setCustomerIdType(type === "01" ? "6" : "1");
    setCustomerIdNumber("");
    setCustomerName("");
    setLines([makeLine()]);
    setComboTarget("");
    setDraftPhone("");
    setStage("draft");
  }

  async function handleAiDraft() {
    const clean = promptText.trim();
    if (!clean) {
      return;
    }
    setHomeError(null);
    setDraftError(null);
    setDrafting(true);
    try {
      const preview = await api.draftFromText(company.id, clean);
      setDocType(preview.document_type);
      const nextIdType: CustomerIdType =
        preview.document_type === "01"
          ? "6"
          : preview.customer.id_type === "6"
            ? "6"
            : "1";
      setCustomerIdType(nextIdType);
      setCustomerIdNumber(preview.customer.id_number === "-" ? "" : preview.customer.id_number);
      setCustomerName(
        preview.customer.lookup_source === "anonymous" ? "" : preview.customer.legal_name
      );
      lastLookedUpRef.current =
        preview.customer.id_number && preview.customer.id_number !== "-"
          ? `${company.id}:${nextIdType}:${preview.customer.id_number}`
          : "";

      const mappedLines: EditableLine[] =
        preview.items.length > 0
          ? preview.items.map((item) => {
              const matched = item.matched_product_id
                ? productById.get(item.matched_product_id)
                : undefined;
              return makeLine({
                description: item.description,
                quantity: item.quantity,
                unitPrice: item.unit_price,
                igvIncluded: item.igv_included,
                productId: matched?.id ?? item.matched_product_id,
                minPrice: matched?.min_price ?? null,
              });
            })
          : [makeLine()];

      setLines(mappedLines);
      setComboTarget("");
      setClarificationQuestion(
        preview.needs_clarification ? preview.clarification_question : null
      );
      setDraftPhone(preview.whatsapp_phone ?? "");
      setLookupHint(null);
      setStage("draft");
    } catch (err) {
      setHomeError(err instanceof Error ? err.message : "No se pudo armar el borrador.");
    } finally {
      setDrafting(false);
    }
  }

  function applyComboAutoBalance(nextLines: EditableLine[], targetStr: string): EditableLine[] {
    if (nextLines.length < 2) {
      return nextLines;
    }
    const targetCents = parseToCents(targetStr);
    if (targetCents === null || targetCents <= 0) {
      return nextLines;
    }

    let leadingSumCents = 0;
    for (let i = 0; i < nextLines.length - 1; i++) {
      const line = nextLines[i];
      if (!line) continue;
      const qtyMilli = parseQuantityMilli(line.quantity);
      const priceCents = parseToCents(line.unitPrice);
      if (qtyMilli === null || priceCents === null) {
        return nextLines;
      }
      leadingSumCents += Math.floor((qtyMilli * priceCents + 500) / 1000);
    }

    const lastLine = nextLines[nextLines.length - 1];
    if (!lastLine) {
      return nextLines;
    }
    const lastQtyMilli = parseQuantityMilli(lastLine.quantity);
    if (lastQtyMilli === null || lastQtyMilli <= 0) {
      return nextLines;
    }

    const remainingCents = targetCents - leadingSumCents;
    if (remainingCents <= 0) {
      return nextLines;
    }
    const lastUnitPriceCents = Math.floor((remainingCents * 1000 + lastQtyMilli / 2) / lastQtyMilli);
    if (lastUnitPriceCents <= 0) {
      return nextLines;
    }

    const updated = [...nextLines];
    updated[updated.length - 1] = {
      ...lastLine,
      unitPrice: centsToDecimalString(lastUnitPriceCents),
    };
    return updated;
  }

  function updateLine(index: number, patch: Partial<EditableLine>) {
    setLines((prev) => {
      const next = prev.map((line, i) => {
        if (i !== index) return line;
        const merged = { ...line, ...patch };

        // Auto-link canonical catalog product when description matches (accent-insensitive)
        if (patch.description !== undefined) {
          const normalizedDesc = normalizeSearchText(patch.description);
          const matched = productByName.get(normalizedDesc);
          if (matched) {
            merged.productId = matched.id;
            merged.minPrice = matched.min_price;
            if (!line.unitPrice.trim() && patch.unitPrice === undefined) {
              merged.unitPrice = matched.suggested_price;
            }
          } else if (line.productId) {
            const currentProd = productById.get(line.productId);
            if (
              currentProd &&
              normalizeSearchText(currentProd.canonical_name) !== normalizedDesc
            ) {
              merged.productId = null;
              merged.minPrice = null;
            }
          }
        }
        return merged;
      });

      if (comboTarget.trim() && index < next.length - 1 && (patch.unitPrice !== undefined || patch.quantity !== undefined)) {
        return applyComboAutoBalance(next, comboTarget);
      }
      return next;
    });
  }

  function handleComboTargetChange(value: string) {
    setComboTarget(value);
    if (value.trim()) {
      setLines((prev) => applyComboAutoBalance(prev, value));
    }
  }

  function isLineBelowMinPrice(line: EditableLine): boolean {
    if (!line.minPrice) return false;
    const minCents = parseToCents(line.minPrice);
    const offeredCents = parseToCents(line.unitPrice);
    return minCents !== null && offeredCents !== null && offeredCents > 0 && offeredCents < minCents;
  }

  async function handleConfirmAndEmit() {
    setDraftError(null);

    const validItems: EmitLineItemPayload[] = [];
    for (const line of lines) {
      const desc = toUpperSpanish(line.description);
      const qtyMilli = parseQuantityMilli(line.quantity);
      const priceCents = parseToCents(line.unitPrice);
      if (!desc || qtyMilli === null || priceCents === null || priceCents <= 0) {
        setDraftError("Completa descripción, cantidad y precio válido en cada ítem.");
        return;
      }
      validItems.push({
        description: desc,
        quantity: line.quantity.trim().replace(",", "."),
        unit_price: centsToDecimalString(priceCents),
        igv_included: line.igvIncluded,
        unit_code: "NIU",
        product_id: line.productId,
      });
    }

    const cleanId = customerIdNumber.replace(/\D/g, "");
    const cleanName = toUpperSpanish(customerName);

    let finalIdType: CustomerIdType = customerIdType;
    let finalIdNumber = cleanId;
    let finalName = cleanName;

    if (docType === "01") {
      if (cleanId.length !== 11 || !cleanName) {
        setDraftError("La factura requiere RUC de 11 dígitos y razón social.");
        return;
      }
      finalIdType = "6";
    } else if (totals.payableTotalCents >= BOLETA_DNI_THRESHOLD_CENTS) {
      const validDni = customerIdType === "1" && cleanId.length === 8;
      const validRuc = customerIdType === "6" && cleanId.length === 11;
      if ((!validDni && !validRuc) || !cleanName) {
        setDraftError("Boleta desde S/ 700.00 requiere DNI o RUC y nombre.");
        return;
      }
    } else if (!cleanId) {
      finalIdType = "-";
      finalIdNumber = "-";
      finalName = cleanName || "CLIENTE VARIOS";
    } else {
      const expected = customerIdType === "6" ? 11 : 8;
      if (cleanId.length !== expected || !cleanName) {
        setDraftError(
          customerIdType === "6"
            ? "Completa los 11 dígitos del RUC y la razón social."
            : "Completa los 8 dígitos del DNI y el nombre."
        );
        return;
      }
    }

    setEmitting(true);
    try {
      const response = await api.emitReceipt(company.id, {
        document_type: docType,
        series: activeSeries,
        customer: {
          id_type: finalIdType,
          id_number: finalIdNumber,
          legal_name: finalName,
        },
        items: validItems,
      });
      setIssuedReceipt(response.receipt);
      onReceiptIssued(response.receipt);
      setStage("success");
    } catch (err) {
      setDraftError(err instanceof Error ? err.message : "No se pudo emitir el comprobante.");
    } finally {
      setEmitting(false);
    }
  }

  function resetToHome() {
    setIssuedReceipt(null);
    setPromptText("");
    setHomeError(null);
    setDraftError(null);
    setStage("home");
  }

  // --- STAGE 3: ISSUED SUCCESS ---
  if (stage === "success" && issuedReceipt) {
    const isException = issuedReceipt.status !== "ACCEPTED";
    return (
      <div className="space-y-4">
        <div className="rounded-2xl border border-[#E5E5E5] bg-white p-5">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-[#666666]">
                {issuedReceipt.document_type === "01" ? "Factura" : "Boleta"}
              </p>
              <h1 className="mt-0.5 text-2xl font-semibold tracking-tight text-[#111111] tabular-nums">
                {issuedReceipt.document_number}
              </h1>
            </div>
            {issuedReceipt.status === "PENDING_VERIFICATION" && (
              <span className="rounded-md bg-[#FEF3C7] px-2.5 py-1 text-xs font-medium text-[#92400E]">
                Pendiente
              </span>
            )}
            {issuedReceipt.status === "REJECTED" && (
              <span className="rounded-md bg-[#FEE2E2] px-2.5 py-1 text-xs font-medium text-[#991B1B]">
                Rechazado
              </span>
            )}
          </div>

          <div className="mt-4 flex items-baseline justify-between border-t border-[#E5E5E5] pt-4">
            <span className="text-sm text-[#525252]">{issuedReceipt.customer.legal_name}</span>
            <span className="text-xl font-semibold text-[#111111] tabular-nums">
              S/ {formatDecimalString(issuedReceipt.payable_total)}
            </span>
          </div>

          {issuedReceipt.sunat_description && (
            <p className="mt-3 text-xs text-[#525252]">{issuedReceipt.sunat_description}</p>
          )}
        </div>

        {!isException && (
          <ShareActions api={api} receipt={issuedReceipt} initialPhone={draftPhone} />
        )}

        <button
          type="button"
          onClick={resetToHome}
          className="w-full rounded-xl border border-[#E5E5E5] bg-white px-4 py-3 text-sm font-medium text-[#111111] transition-colors hover:bg-[#F2F2EE]"
        >
          Nuevo comprobante
        </button>
      </div>
    );
  }

  // --- STAGE 2: INLINE EDITABLE HITL CONFIRMATION ---
  if (stage === "draft") {
    return (
      <div className="space-y-4 pb-24">
        <div className="flex items-center justify-between">
          <button
            type="button"
            onClick={() => setStage("home")}
            className="flex items-center gap-1.5 text-sm font-medium text-[#525252] hover:text-[#111111]"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Volver</span>
          </button>

          <div className="inline-flex rounded-lg border border-[#E5E5E5] bg-white p-0.5">
            <button
              type="button"
              onClick={() => {
                setDocType("03");
                if (customerIdType === "6" && !customerIdNumber) {
                  setCustomerIdType("1");
                }
              }}
              className={`rounded-md px-3 py-1 text-xs font-medium transition-colors ${
                docType === "03" ? "bg-[#111111] text-white" : "text-[#525252]"
              }`}
            >
              Boleta
            </button>
            <button
              type="button"
              onClick={() => {
                setDocType("01");
                setCustomerIdType("6");
              }}
              className={`rounded-md px-3 py-1 text-xs font-medium transition-colors ${
                docType === "01" ? "bg-[#111111] text-white" : "text-[#525252]"
              }`}
            >
              Factura
            </button>
          </div>
        </div>

        {clarificationQuestion && (
          <div className="rounded-xl border border-[#E5E5E5] bg-[#FAF7F0] px-3.5 py-2.5 text-sm text-[#7A4B00]">
            {clarificationQuestion}
          </div>
        )}

        {/* Customer Card */}
        <section className="rounded-2xl border border-[#E5E5E5] bg-white p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[#111111]">Cliente</h2>
            {docType === "03" && (
              <div className="inline-flex rounded-md border border-[#E5E5E5] bg-[#F7F7F5] p-0.5 text-xs">
                <button
                  type="button"
                  onClick={() => setCustomerIdType("1")}
                  className={`rounded px-2 py-0.5 font-medium ${
                    customerIdType === "1" ? "bg-white text-[#111111]" : "text-[#666666]"
                  }`}
                >
                  DNI
                </button>
                <button
                  type="button"
                  onClick={() => setCustomerIdType("6")}
                  className={`rounded px-2 py-0.5 font-medium ${
                    customerIdType === "6" ? "bg-white text-[#111111]" : "text-[#666666]"
                  }`}
                >
                  RUC
                </button>
              </div>
            )}
          </div>

          <div className="space-y-3">
            <div className="flex gap-2">
              <input
                type="text"
                inputMode="numeric"
                aria-label={customerIdType === "6" ? "RUC" : "DNI"}
                maxLength={customerIdType === "6" ? 11 : 8}
                value={customerIdNumber}
                onChange={(e) => {
                  setLookupHint(null);
                  setCustomerIdNumber(e.target.value.replace(/\D/g, ""));
                }}
                placeholder={
                  customerIdType === "6"
                    ? "RUC (11 dígitos)"
                    : requiresCustomerId
                      ? "DNI obligatorio (8 dígitos)"
                      : "DNI opcional (8 dígitos)"
                }
                className="min-w-0 flex-1 rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-3 py-2 text-sm tabular-nums outline-none focus:border-[#111111] focus:bg-white"
              />
              <button
                type="button"
                onClick={() => runIdentityLookup(customerIdType, customerIdNumber)}
                disabled={lookingUpCustomer || !customerIdNumber.trim()}
                className="flex shrink-0 items-center gap-1.5 rounded-lg border border-[#E5E5E5] bg-white px-3 py-2 text-xs font-medium text-[#111111] hover:bg-[#F7F7F5] disabled:opacity-40"
              >
                <Search className="h-3.5 w-3.5" />
                <span>{lookingUpCustomer ? "..." : "Buscar"}</span>
              </button>
            </div>

            <div>
              <label
                htmlFor="customer-name"
                className="mb-1 block text-[11px] font-medium text-neutral-500"
              >
                Nombre / Razón social
              </label>
              <input
                id="customer-name"
                type="text"
                value={customerName}
                onChange={(e) => setCustomerName(e.target.value)}
                onBlur={() => setCustomerName((prev) => prev.toUpperCase())}
                placeholder={
                  docType === "01"
                    ? "Razón social"
                    : requiresCustomerId
                      ? "Nombre completo"
                      : "CLIENTE VARIOS"
                }
                className="w-full rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-3 py-2 text-sm uppercase placeholder:normal-case outline-none focus:border-[#111111] focus:bg-white"
              />
            </div>

            {lookupHint && <p className="text-xs text-[#7A4B00]">{lookupHint}</p>}
            {docType === "03" &&
              totals.payableTotalCents >= BOLETA_DNI_THRESHOLD_CENTS &&
              (!customerIdNumber.trim() || !customerName.trim()) && (
                <p className="text-xs text-[#92400E]">
                  Boleta desde S/ 700.00 requiere DNI o RUC y nombre.
                </p>
              )}
          </div>
        </section>

        {/* Line Items Card */}
        <section className="rounded-2xl border border-[#E5E5E5] bg-white p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[#111111]">Productos</h2>
            <button
              type="button"
              onClick={() => setLines((prev) => [...prev, makeLine()])}
              className="flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-[#111111] hover:bg-[#F2F2EE]"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Ítem</span>
            </button>
          </div>

          <div className="divide-y divide-[#E5E5E5]">
            {lines.map((line, index) => {
              const belowMin = isLineBelowMinPrice(line);
              return (
                <div key={line.key} className="space-y-2.5 py-3 first:pt-0 last:pb-0">
                  <div className="flex items-start gap-2">
                    <input
                      type="text"
                      autoComplete="off"
                      aria-label={`Descripción ítem ${index + 1}`}
                      value={line.description}
                      onChange={(e) => updateLine(index, { description: e.target.value })}
                      onBlur={() =>
                        updateLine(index, { description: line.description.toUpperCase() })
                      }
                      placeholder="Descripción del producto"
                      className="min-w-0 flex-1 rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-3 py-2 text-sm uppercase placeholder:normal-case outline-none focus:border-[#111111] focus:bg-white"
                    />
                    <button
                      type="button"
                      aria-label={`Buscar producto ítem ${index + 1}`}
                      onClick={() => setPickerLineIndex(index)}
                      className="flex h-9 shrink-0 items-center gap-1.5 rounded-lg border border-[#E5E5E5] bg-white px-2.5 text-xs font-medium text-[#111111] hover:border-[#111111] hover:bg-[#F7F7F5]"
                    >
                      <Search className="h-3.5 w-3.5" />
                      <span>Catálogo</span>
                    </button>
                    {lines.length > 1 && (
                      <button
                        type="button"
                        aria-label={`Eliminar ítem ${index + 1}`}
                        onClick={() =>
                          setLines((prev) => prev.filter((_, idx) => idx !== index))
                        }
                        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-[#737373] hover:bg-[#F2F2EE] hover:text-[#111111]"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    )}
                  </div>

                  <div className="flex items-end gap-2">
                    <div className="w-20">
                      <label
                        htmlFor={`item-qty-${line.key}`}
                        className="mb-1 block text-[11px] font-medium text-neutral-500"
                      >
                        Cant.
                      </label>
                      <input
                        id={`item-qty-${line.key}`}
                        type="text"
                        inputMode="decimal"
                        aria-label={`Cantidad ítem ${index + 1}`}
                        value={line.quantity}
                        onChange={(e) => updateLine(index, { quantity: e.target.value })}
                        placeholder="Cant."
                        className="w-full rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-2.5 py-2 text-sm tabular-nums outline-none focus:border-[#111111] focus:bg-white"
                      />
                    </div>
                    <div className="flex-1">
                      <label
                        htmlFor={`item-price-${line.key}`}
                        className="mb-1 block text-[11px] font-medium text-neutral-500"
                      >
                        Precio unit. (S/)
                      </label>
                      <input
                        id={`item-price-${line.key}`}
                        type="text"
                        inputMode="decimal"
                        aria-label={`Precio S/ ítem ${index + 1}`}
                        value={line.unitPrice}
                        onChange={(e) => updateLine(index, { unitPrice: e.target.value })}
                        placeholder="Precio S/"
                        className="w-full rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-2.5 py-2 text-sm tabular-nums outline-none focus:border-[#111111] focus:bg-white"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => updateLine(index, { igvIncluded: !line.igvIncluded })}
                      className="shrink-0 rounded-lg border border-[#E5E5E5] bg-white px-2.5 py-2 text-xs font-medium text-[#525252] hover:border-[#111111] hover:text-[#111111]"
                    >
                      {line.igvIncluded ? "Inc. IGV" : "+ IGV"}
                    </button>
                  </div>

                  {belowMin && (
                    <div className="flex items-center gap-2">
                      <span className="rounded-md bg-[#FEF3C7] px-2 py-0.5 text-xs font-medium text-[#92400E]">
                        Bajo mínimo
                      </span>
                      <span className="text-xs text-[#666666] tabular-nums">
                        Mín. S/ {formatDecimalString(line.minPrice ?? "")}
                      </span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Discreet Combo Auto-Balance helper when 2+ items */}
          {lines.length >= 2 && (
            <div className="mt-3 flex items-center justify-between gap-3 border-t border-[#E5E5E5] pt-3">
              <label htmlFor="combo-target" className="text-xs font-medium text-[#525252]">
                Total paquete (S/)
              </label>
              <input
                id="combo-target"
                type="text"
                inputMode="decimal"
                value={comboTarget}
                onChange={(e) => handleComboTargetChange(e.target.value)}
                placeholder="Opcional"
                className="w-28 rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-2.5 py-1.5 text-right text-xs tabular-nums outline-none focus:border-[#111111] focus:bg-white"
              />
            </div>
          )}
        </section>

        {/* Checkout-style Totals Card */}
        <section className="rounded-2xl border border-[#E5E5E5] bg-white p-4">
          <div className="space-y-1.5 text-sm">
            <div className="flex justify-between text-[#525252]">
              <span>Op. gravada</span>
              <span className="tabular-nums">S/ {formatCents(totals.opGravadaCents)}</span>
            </div>
            <div className="flex justify-between text-[#525252]">
              <span>IGV (18%)</span>
              <span className="tabular-nums">S/ {formatCents(totals.igvCents)}</span>
            </div>
            <div className="flex justify-between border-t border-[#E5E5E5] pt-2 text-base font-semibold text-[#111111]">
              <span>Total</span>
              <span className="tabular-nums">S/ {formatCents(totals.payableTotalCents)}</span>
            </div>
          </div>
        </section>

        {draftError && (
          <p role="alert" className="text-sm text-[#B42318]">
            {draftError}
          </p>
        )}

        {/* Sticky Bottom CTA */}
        <div className="safe-pb fixed inset-x-0 bottom-14 z-10 border-t border-[#E5E5E5] bg-white px-4 pt-3 sm:bottom-0">
          <div className="mx-auto max-w-lg">
            <button
              type="button"
              onClick={handleConfirmAndEmit}
              disabled={emitting}
              className="flex w-full items-center justify-center rounded-xl bg-[#111111] px-4 py-3 text-sm font-medium text-white transition-opacity hover:opacity-90 disabled:opacity-40"
            >
              {emitting
                ? "Emitiendo en SUNAT..."
                : `Confirmar y emitir (${activeSeries}) · S/ ${formatCents(totals.payableTotalCents)}`}
            </button>
          </div>
        </div>

        <ProductPickerModal
          isOpen={pickerLineIndex !== null}
          products={products}
          initialQuery={pickerLineIndex !== null ? (lines[pickerLineIndex]?.description ?? "") : ""}
          onSelectProduct={(product) => {
            if (pickerLineIndex !== null) {
              updateLine(pickerLineIndex, {
                description: toUpperSpanish(product.canonical_name),
                productId: product.id,
                minPrice: product.min_price,
                unitPrice: product.suggested_price,
              });
            }
            setPickerLineIndex(null);
          }}
          onSelectFreeText={(description) => {
            if (pickerLineIndex !== null) {
              updateLine(pickerLineIndex, {
                description: toUpperSpanish(description),
                productId: null,
                minPrice: null,
              });
            }
            setPickerLineIndex(null);
          }}
          onClose={() => setPickerLineIndex(null)}
        />
      </div>
    );
  }

  // --- STAGE 1: MINIMALIST HOME ---
  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-[#E5E5E5] bg-white p-4">
        <label htmlFor="ai-prompt" className="sr-only">
          Describe la venta
        </label>
        <textarea
          id="ai-prompt"
          rows={3}
          value={promptText}
          onChange={(e) => setPromptText(e.target.value)}
          placeholder="Ej: Boleta por 1 cómoda 1.20 a 360 y 2 sillas a 55"
          className="w-full resize-none rounded-xl border border-[#E5E5E5] bg-[#F7F7F5] p-3 text-sm text-[#111111] outline-none transition-colors focus:border-[#111111] focus:bg-white"
        />

        <div className="mt-3 flex items-center gap-2">
          {speechSupported && (
            <button
              type="button"
              onClick={toggleVoiceInput}
              aria-label={listening ? "Detener dictado" : "Dictar por voz"}
              className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border transition-colors ${
                listening
                  ? "border-[#111111] bg-[#111111] text-white"
                  : "border-[#E5E5E5] bg-white text-[#111111] hover:bg-[#F2F2EE]"
              }`}
            >
              {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            </button>
          )}

          <button
            type="button"
            onClick={handleAiDraft}
            disabled={drafting || !promptText.trim()}
            className="h-11 flex-1 rounded-xl bg-[#111111] px-4 text-sm font-medium text-white transition-opacity hover:opacity-90 disabled:opacity-40"
          >
            {drafting ? "Armando borrador..." : "Armar borrador"}
          </button>
        </div>

        {homeError && (
          <p role="alert" className="mt-3 text-sm text-[#B42318]">
            {homeError}
          </p>
        )}
      </div>

      {/* Quiet Direct Manual Triggers */}
      <div className="grid grid-cols-2 gap-3">
        <button
          type="button"
          onClick={() => openManualDraft("03")}
          className="h-12 rounded-xl border border-[#E5E5E5] bg-white px-4 text-sm font-medium text-[#111111] transition-colors hover:border-[#111111]"
        >
          Nueva boleta
        </button>
        <button
          type="button"
          onClick={() => openManualDraft("01")}
          className="h-12 rounded-xl border border-[#E5E5E5] bg-white px-4 text-sm font-medium text-[#111111] transition-colors hover:border-[#111111]"
        >
          Nueva factura
        </button>
      </div>
    </div>
  );
}
