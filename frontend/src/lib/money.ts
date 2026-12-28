/** Exact integer-cent helpers for lightweight UI previews and formatting.
 *  Server-side Python Decimal arithmetic remains the single source of truth for SUNAT.
 */

export const BOLETA_DNI_THRESHOLD_CENTS = 70_000; // S/ 700.00

/** Parse a decimal string (e.g., "150.50", "360") into exact integer cents. Returns null if invalid. */
export function parseToCents(raw: string): number | null {
  const cleaned = raw.trim().replace(",", ".");
  if (!/^\d+(\.\d{0,4})?$/.test(cleaned)) {
    return null;
  }
  const [wholePart = "0", fracPart = ""] = cleaned.split(".");
  const paddedFrac = (fracPart + "00").slice(0, 2);
  const thirdDigit = fracPart.length > 2 ? Number(fracPart[2]) : 0;
  let cents = Number(wholePart) * 100 + Number(paddedFrac);
  if (thirdDigit >= 5) {
    cents += 1;
  }
  return Number.isSafeInteger(cents) ? cents : null;
}

/** Parse a positive decimal quantity string into scaled milli-units (x1000) to avoid floats. */
export function parseQuantityMilli(raw: string): number | null {
  const cleaned = raw.trim().replace(",", ".");
  if (!/^\d+(\.\d{0,3})?$/.test(cleaned)) {
    return null;
  }
  const [wholePart = "0", fracPart = ""] = cleaned.split(".");
  const padded = (fracPart + "000").slice(0, 3);
  const milli = Number(wholePart) * 1000 + Number(padded);
  return milli > 0 && Number.isSafeInteger(milli) ? milli : null;
}

/** Convert integer cents back to a 2-decimal string (e.g., 150000 -> "1500.00"). */
export function centsToDecimalString(cents: number): string {
  const sign = cents < 0 ? "-" : "";
  const abs = Math.abs(Math.round(cents));
  const whole = Math.floor(abs / 100);
  const frac = String(abs % 100).padStart(2, "0");
  return `${sign}${whole}.${frac}`;
}

/** Format integer cents with Peruvian thousands separator (e.g., 150000 -> "1,500.00"). */
export function formatCents(cents: number): string {
  const sign = cents < 0 ? "-" : "";
  const abs = Math.abs(Math.round(cents));
  const whole = Math.floor(abs / 100).toLocaleString("en-US");
  const frac = String(abs % 100).padStart(2, "0");
  return `${sign}${whole}.${frac}`;
}

/** Format a backend decimal string (e.g., "1500.00") with thousands commas ("1,500.00"). */
export function formatDecimalString(raw: string): string {
  const cents = parseToCents(raw);
  return cents === null ? raw : formatCents(cents);
}

export interface PreviewTotals {
  opGravadaCents: number;
  igvCents: number;
  payableTotalCents: number;
}

/** Compute lightweight checkout preview totals using integer cents (HALF_UP). */
export function computePreviewTotals(
  lines: ReadonlyArray<{ quantity: string; unitPrice: string; igvIncluded: boolean }>
): PreviewTotals {
  let opGravadaCents = 0;
  let igvCents = 0;

  for (const line of lines) {
    const qtyMilli = parseQuantityMilli(line.quantity);
    const priceCents = parseToCents(line.unitPrice);
    if (qtyMilli === null || priceCents === null || priceCents <= 0) {
      continue;
    }

    // Round HALF_UP: (qtyMilli * priceCents + 500) / 1000
    const rawLineCents = Math.floor((qtyMilli * priceCents + 500) / 1000);

    if (line.igvIncluded) {
      // Base = lineTotal / 1.18 = (lineTotal * 100) / 118 rounded HALF_UP
      const baseCents = Math.floor((rawLineCents * 100 + 59) / 118);
      const lineIgv = rawLineCents - baseCents;
      opGravadaCents += baseCents;
      igvCents += lineIgv;
    } else {
      const baseCents = rawLineCents;
      const lineIgv = Math.floor((baseCents * 18 + 50) / 100);
      opGravadaCents += baseCents;
      igvCents += lineIgv;
    }
  }

  return {
    opGravadaCents,
    igvCents,
    payableTotalCents: opGravadaCents + igvCents,
  };
}

/** Format an ISO date string ("2026-12-27") to Peruvian DD/MM/YYYY format. */
export function formatPeruvianDate(isoDate: string): string {
  const parts = isoDate.split("-");
  if (parts.length !== 3) {
    return isoDate;
  }
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}
