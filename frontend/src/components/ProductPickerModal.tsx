import { Plus, Search, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { formatDecimalString } from "../lib/money";
import { matchesAccentInsensitive, toUpperSpanish } from "../lib/text";
import type { Product } from "../types/api";

interface ProductPickerModalProps {
  isOpen: boolean;
  products: Product[];
  initialQuery?: string;
  onSelectProduct: (product: Product) => void;
  onSelectFreeText: (description: string) => void;
  onClose: () => void;
}

/** Mobile-first bottom-sheet / modal product picker replacing native <datalist>. */
export function ProductPickerModal({
  isOpen,
  products,
  initialQuery = "",
  onSelectProduct,
  onSelectFreeText,
  onClose,
}: ProductPickerModalProps) {
  const [query, setQuery] = useState(initialQuery);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setQuery(initialQuery);
    const frame = window.requestAnimationFrame(() => {
      inputRef.current?.focus();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [isOpen, initialQuery]);

  useEffect(() => {
    if (!isOpen) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  const filteredProducts = useMemo(
    () =>
      products.filter((product) =>
        matchesAccentInsensitive(query, product.canonical_name, product.category)
      ),
    [products, query]
  );

  if (!isOpen) {
    return null;
  }

  const trimmedUpper = toUpperSpanish(query);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Seleccionar producto"
      className="fixed inset-0 z-40 flex items-end justify-center bg-black/40 sm:items-center sm:p-4"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="flex max-h-[85vh] w-full max-w-lg flex-col overflow-hidden rounded-t-2xl border border-[#E5E5E5] bg-white sm:rounded-2xl">
        {/* Sticky search header */}
        <div className="border-b border-[#E5E5E5] bg-white p-4">
          <div className="mb-3 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#111111]">Seleccionar producto</h2>
            <button
              type="button"
              onClick={onClose}
              aria-label="Cerrar selector de productos"
              className="flex h-8 w-8 items-center justify-center rounded-lg text-[#666666] hover:bg-[#F2F2EE] hover:text-[#111111]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#737373]" />
            <input
              ref={inputRef}
              type="search"
              aria-label="Buscar producto en catálogo"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Buscar producto o escribir libre..."
              className="h-11 w-full rounded-xl border border-[#E5E5E5] bg-[#F7F7F5] pl-9 pr-3 text-sm uppercase text-[#111111] placeholder:normal-case outline-none focus:border-[#111111] focus:bg-white"
            />
          </div>

          {trimmedUpper.length > 0 && (
            <button
              type="button"
              onClick={() => onSelectFreeText(trimmedUpper)}
              className="mt-2.5 flex w-full items-center gap-2 rounded-xl border border-[#E5E5E5] bg-[#F7F7F5] px-3 py-2.5 text-left text-xs font-medium text-[#111111] transition-colors hover:border-[#111111] hover:bg-white"
            >
              <Plus className="h-4 w-4 shrink-0" />
              <span className="break-words">
                Usar &ldquo;{trimmedUpper}&rdquo; como producto libre
              </span>
            </button>
          )}
        </div>

        {/* Scrollable vertical product list */}
        <div className="flex-1 overflow-y-auto">
          {filteredProducts.length === 0 ? (
            <div className="px-4 py-10 text-center text-sm text-[#666666]">
              Sin coincidencias en el catálogo.
            </div>
          ) : (
            <div className="divide-y divide-[#E5E5E5]">
              {filteredProducts.map((product) => (
                <button
                  key={product.id}
                  type="button"
                  onClick={() => onSelectProduct(product)}
                  className="flex min-h-[60px] w-full items-start justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-[#F7F7F5]"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <p className="break-words text-sm font-medium leading-snug text-[#111111]">
                      {product.canonical_name}
                    </p>
                    <div className="flex flex-wrap items-center gap-2">
                      {product.category && (
                        <span className="rounded-md bg-[#F2F2EE] px-2 py-0.5 text-[11px] font-medium text-[#525252]">
                          {product.category}
                        </span>
                      )}
                      {product.min_price && (
                        <span className="text-[11px] text-[#737373] tabular-nums">
                          Mín. S/ {formatDecimalString(product.min_price)}
                        </span>
                      )}
                    </div>
                  </div>

                  <span className="shrink-0 pt-0.5 text-sm font-semibold text-[#111111] tabular-nums">
                    S/ {formatDecimalString(product.suggested_price)}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
