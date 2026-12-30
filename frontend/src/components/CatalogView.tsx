import { ArrowLeft, ChevronRight, Plus, Search } from "lucide-react";
import { type FormEvent, useMemo, useState } from "react";

import type { SoliaApiClient } from "../lib/api";
import { toUserFriendlyErrorMessage } from "../lib/errors";
import { centsToDecimalString, formatDecimalString, parseToCents } from "../lib/money";
import { matchesAccentInsensitive, toUpperSpanish } from "../lib/text";
import type { Product } from "../types/api";
import { ListSkeleton } from "./ListSkeleton";

interface CatalogViewProps {
  api: SoliaApiClient;
  companyId: string;
  products: Product[];
  loading: boolean;
  onProductsChanged: (nextProducts: Product[]) => void;
}

export function CatalogView({
  api,
  companyId,
  products,
  loading,
  onProductsChanged,
}: CatalogViewProps) {
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<Product | "new" | null>(null);

  // Form fields
  const [name, setName] = useState("");
  const [category, setCategory] = useState("");
  const [suggestedPrice, setSuggestedPrice] = useState("");
  const [minPrice, setMinPrice] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const filtered = useMemo(
    () =>
      products.filter((p) => matchesAccentInsensitive(query, p.canonical_name, p.category)),
    [products, query]
  );

  function openNewForm() {
    setError(null);
    setName("");
    setCategory("");
    setSuggestedPrice("");
    setMinPrice("");
    setEditing("new");
  }

  function openEditForm(product: Product) {
    setError(null);
    setName(product.canonical_name);
    setCategory(product.category ?? "");
    setSuggestedPrice(product.suggested_price);
    setMinPrice(product.min_price ?? "");
    setEditing(product);
  }

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    setError(null);

    const cleanName = toUpperSpanish(name);
    const suggestedCents = parseToCents(suggestedPrice);
    if (!cleanName || suggestedCents === null || suggestedCents <= 0) {
      setError("Ingresa un nombre y precio sugerido válido.");
      return;
    }

    let minPriceStr: string | null = null;
    if (minPrice.trim()) {
      const minCents = parseToCents(minPrice);
      if (minCents === null || minCents <= 0) {
        setError("El precio mínimo debe ser un monto válido.");
        return;
      }
      if (minCents > suggestedCents) {
        setError("El precio mínimo no puede superar al precio sugerido.");
        return;
      }
      minPriceStr = centsToDecimalString(minCents);
    }

    setSaving(true);
    try {
      if (editing === "new") {
        const created = await api.createProduct(companyId, {
          canonical_name: cleanName,
          category: category.trim() || null,
          suggested_price: centsToDecimalString(suggestedCents),
          min_price: minPriceStr,
        });
        const next = [...products, created].sort((a, b) =>
          a.canonical_name.localeCompare(b.canonical_name)
        );
        onProductsChanged(next);
      } else if (editing) {
        const updated = await api.updateProduct(companyId, editing.id, {
          canonical_name: cleanName,
          category: category.trim() || null,
          suggested_price: centsToDecimalString(suggestedCents),
          min_price: minPriceStr,
          clear_min_price: minPriceStr === null,
        });
        const next = products
          .map((p) => (p.id === updated.id ? updated : p))
          .sort((a, b) => a.canonical_name.localeCompare(b.canonical_name));
        onProductsChanged(next);
      }
      setEditing(null);
    } catch (err) {
      setError(toUserFriendlyErrorMessage(err, "write", "No se pudo guardar el producto."));
    } finally {
      setSaving(false);
    }
  }

  // Flat inline create/edit form (zero nested modals)
  if (editing !== null) {
    return (
      <div className="space-y-4">
        <button
          type="button"
          onClick={() => setEditing(null)}
          className="flex items-center gap-1.5 text-sm font-medium text-[#525252] hover:text-[#111111]"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Catálogo</span>
        </button>

        <form
          onSubmit={handleSave}
          className="space-y-4 rounded-2xl border border-[#E5E5E5] bg-white p-5"
        >
          <h1 className="text-base font-semibold text-[#111111]">
            {editing === "new" ? "Nuevo producto" : "Editar producto"}
          </h1>

          <div>
            <label htmlFor="prod-name" className="mb-1 block text-xs font-medium text-[#525252]">
              Nombre
            </label>
            <input
              id="prod-name"
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              onBlur={() => setName((prev) => prev.toUpperCase())}
              placeholder="Ej: CÓMODA DE MELAMINA 1.20M"
              className="w-full rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-3 py-2 text-sm uppercase placeholder:normal-case outline-none focus:border-[#111111] focus:bg-white"
            />
          </div>

          <div>
            <label
              htmlFor="prod-category"
              className="mb-1 block text-xs font-medium text-[#525252]"
            >
              Categoría (opcional)
            </label>
            <input
              id="prod-category"
              type="text"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              placeholder="Dormitorio"
              className="w-full rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-3 py-2 text-sm outline-none focus:border-[#111111] focus:bg-white"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label
                htmlFor="prod-suggested"
                className="mb-1 block text-xs font-medium text-[#525252]"
              >
                Precio sugerido (S/)
              </label>
              <input
                id="prod-suggested"
                type="text"
                inputMode="decimal"
                required
                value={suggestedPrice}
                onChange={(e) => setSuggestedPrice(e.target.value)}
                placeholder="360.00"
                className="w-full rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-3 py-2 text-sm tabular-nums outline-none focus:border-[#111111] focus:bg-white"
              />
            </div>

            <div>
              <label htmlFor="prod-min" className="mb-1 block text-xs font-medium text-[#525252]">
                Precio mínimo (S/)
              </label>
              <input
                id="prod-min"
                type="text"
                inputMode="decimal"
                value={minPrice}
                onChange={(e) => setMinPrice(e.target.value)}
                placeholder="Opcional"
                className="w-full rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-3 py-2 text-sm tabular-nums outline-none focus:border-[#111111] focus:bg-white"
              />
            </div>
          </div>

          {error && (
            <p role="alert" className="text-sm text-[#B42318]">
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={saving}
            className="w-full rounded-xl bg-[#111111] px-4 py-2.5 text-sm font-medium text-white hover:opacity-90 disabled:opacity-40"
          >
            {saving ? "Guardando..." : "Guardar"}
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <div className="relative min-w-0 flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#737373]" />
          <input
            type="search"
            aria-label="Buscar producto"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Buscar producto..."
            className="h-11 w-full rounded-xl border border-[#E5E5E5] bg-white pl-9 pr-3 text-sm outline-none focus:border-[#111111]"
          />
        </div>
        <button
          type="button"
          onClick={openNewForm}
          className="flex h-11 shrink-0 items-center gap-1.5 rounded-xl bg-[#111111] px-3.5 text-sm font-medium text-white hover:opacity-90"
        >
          <Plus className="h-4 w-4" />
          <span>Producto</span>
        </button>
      </div>

      {loading ? (
        <ListSkeleton rows={5} />
      ) : filtered.length === 0 ? (
        <div className="rounded-2xl border border-[#E5E5E5] bg-white px-4 py-10 text-center text-sm text-[#666666]">
          No hay productos registrados.
        </div>
      ) : (
        <div className="divide-y divide-[#E5E5E5] overflow-hidden rounded-2xl border border-[#E5E5E5] bg-white">
          {filtered.map((product) => (
            <button
              key={product.id}
              type="button"
              onClick={() => openEditForm(product)}
              className="flex min-h-[60px] w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-[#F7F7F5]"
            >
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-[#111111]">
                  {product.canonical_name}
                </p>
                {product.min_price && (
                  <p className="mt-0.5 text-xs text-[#666666] tabular-nums">
                    Mín. S/ {formatDecimalString(product.min_price)}
                  </p>
                )}
              </div>

              <div className="flex shrink-0 items-center gap-2">
                <span className="text-sm font-semibold text-[#111111] tabular-nums">
                  S/ {formatDecimalString(product.suggested_price)}
                </span>
                <ChevronRight className="h-4 w-4 text-[#A3A3A3]" />
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
