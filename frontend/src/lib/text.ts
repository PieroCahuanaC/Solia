/** Normalize text for accent/diacritic-insensitive, case-insensitive search. */
export function normalizeSearchText(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim()
    .replace(/\s+/g, " ");
}

/** Return true if all space-separated query tokens match across the candidate fields. */
export function matchesAccentInsensitive(
  query: string,
  ...fields: Array<string | null | undefined>
): boolean {
  const normalizedQuery = normalizeSearchText(query);
  if (!normalizedQuery) {
    return true;
  }
  const haystack = normalizeSearchText(fields.filter(Boolean).join(" "));
  return normalizedQuery.split(" ").every((token) => haystack.includes(token));
}

/** Trim and convert text to uppercase while preserving Spanish characters (Ñ, ÁÉÍÓÚÜ). */
export function toUpperSpanish(value: string): string {
  return value.trim().toUpperCase();
}
