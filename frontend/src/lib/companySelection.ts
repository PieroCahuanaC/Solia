import type { Company } from "../types/api";

export const SELECTED_COMPANY_STORAGE_KEY = "solia:selected_company_id";

function getBrowserStorage(storage?: Storage): Storage | null {
  if (storage) {
    return storage;
  }
  if (typeof window === "undefined") {
    return null;
  }
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

/** Safely read the last selected company_id from localStorage. */
export function readStoredCompanyId(storage?: Storage): string | null {
  const store = getBrowserStorage(storage);
  if (!store) {
    return null;
  }
  try {
    const value = store.getItem(SELECTED_COMPANY_STORAGE_KEY)?.trim();
    return value ? value : null;
  } catch {
    return null;
  }
}

/** Safely persist (or clear) the selected company_id in localStorage. */
export function saveStoredCompanyId(companyId: string | null, storage?: Storage): void {
  const store = getBrowserStorage(storage);
  if (!store) {
    return;
  }
  try {
    if (companyId && companyId.trim()) {
      store.setItem(SELECTED_COMPANY_STORAGE_KEY, companyId.trim());
    } else {
      store.removeItem(SELECTED_COMPANY_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota or private-mode restrictions
  }
}

/**
 * Resolve a valid active company_id from the server's list.
 * If preferredId is missing or no longer present (e.g., Beta company deactivated),
 * automatically falls back to the first available active company.
 */
export function resolveSelectedCompanyId(
  companies: ReadonlyArray<Pick<Company, "id">>,
  preferredId: string | null
): string | null {
  if (preferredId && companies.some((company) => company.id === preferredId)) {
    return preferredId;
  }
  return companies[0]?.id ?? null;
}

/** Resolve active company_id against localStorage and immediately update storage if fallback occurred. */
export function syncSelectedCompanyId(
  companies: ReadonlyArray<Pick<Company, "id">>,
  currentId: string | null,
  storage?: Storage
): string | null {
  const preferred = currentId ?? readStoredCompanyId(storage);
  const resolved = resolveSelectedCompanyId(companies, preferred);
  saveStoredCompanyId(resolved, storage);
  return resolved;
}
