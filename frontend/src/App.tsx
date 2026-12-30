import type { Session } from "@supabase/supabase-js";
import { useCallback, useEffect, useMemo, useState } from "react";

import { AppShell, type AppTab } from "./components/AppShell";
import { CatalogView } from "./components/CatalogView";
import { EmitView } from "./components/EmitView";
import { HistoryView } from "./components/HistoryView";
import { ListSkeleton } from "./components/ListSkeleton";
import { LoginView } from "./components/LoginView";
import { ReceiptDetailView } from "./components/ReceiptDetailView";
import { ServerStatusBanner } from "./components/ServerStatusBanner";
import { createSoliaApiClient } from "./lib/api";
import {
  readStoredCompanyId,
  saveStoredCompanyId,
  syncSelectedCompanyId,
} from "./lib/companySelection";
import { isNetworkOrTransientError, toUserFriendlyErrorMessage } from "./lib/errors";
import { isSupabaseConfigured, supabase } from "./lib/supabase";
import {
  COLD_START_TIMEOUT_MESSAGE,
  isTransientWakeupError,
  runWithColdStartRetry,
} from "./lib/wakeup";
import type { Company, DocumentSeries, Product, Receipt } from "./types/api";

type BackendWakeStatus = "idle" | "waking" | "ready" | "error";
type CompaniesLoadState = "idle" | "loading" | "loaded" | "error";

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [authReady, setAuthReady] = useState(!isSupabaseConfigured);

  const [backendStatus, setBackendStatus] = useState<BackendWakeStatus>("idle");
  const [backendSlow, setBackendSlow] = useState(false);
  const [healthRetryCount, setHealthRetryCount] = useState(0);

  const [activeTab, setActiveTab] = useState<AppTab>("emit");
  const [companies, setCompanies] = useState<Company[]>([]);
  const [selectedCompanyId, setSelectedCompanyId] = useState<string | null>(() =>
    readStoredCompanyId()
  );
  const [companiesLoadState, setCompaniesLoadState] = useState<CompaniesLoadState>("idle");
  const [companiesSlow, setCompaniesSlow] = useState(false);
  const [companiesError, setCompaniesError] = useState<string | null>(null);
  const [companiesRetryCount, setCompaniesRetryCount] = useState(0);

  const [seriesList, setSeriesList] = useState<DocumentSeries[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [receipts, setReceipts] = useState<Receipt[]>([]);
  const [loadingTenantData, setLoadingTenantData] = useState(false);
  const [tenantError, setTenantError] = useState<string | null>(null);
  const [selectedReceipt, setSelectedReceipt] = useState<Receipt | null>(null);

  useEffect(() => {
    if (!supabase) {
      setAuthReady(true);
      return;
    }
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setAuthReady(true);
    });
    const { data: listener } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession);
    });
    return () => listener.subscription.unsubscribe();
  }, []);

  const handleSignOut = useCallback(async () => {
    setSelectedReceipt(null);
    setCompanies([]);
    setSelectedCompanyId(null);
    setCompaniesLoadState("idle");
    setCompaniesError(null);
    setCompaniesSlow(false);
    if (supabase) {
      await supabase.auth.signOut();
    }
    setSession(null);
  }, []);

  const api = useMemo(
    () =>
      createSoliaApiClient({
        getAccessToken: async () => {
          if (!supabase) return null;
          const { data } = await supabase.auth.getSession();
          return data.session?.access_token ?? null;
        },
        onUnauthorized: () => {
          void handleSignOut();
        },
      }),
    [handleSignOut]
  );

  // Immediately ping GET /health on app load (even on Login screen) to wake Render in background
  useEffect(() => {
    const controller = new AbortController();
    setBackendStatus("waking");
    setBackendSlow(false);

    runWithColdStartRetry((attemptSignal) => api.checkHealth(attemptSignal), {
      signal: controller.signal,
      onSlow: () => setBackendSlow(true),
    })
      .then(() => {
        if (controller.signal.aborted) return;
        setBackendStatus("ready");
        setBackendSlow(false);
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        setBackendStatus("error");
        setBackendSlow(false);
      });

    return () => {
      controller.abort();
    };
  }, [api, healthRetryCount]);

  // Load multi-RUC companies when authenticated, tolerating Render cold-start retries
  useEffect(() => {
    if (!session) {
      setCompaniesLoadState("idle");
      setCompaniesSlow(false);
      setCompaniesError(null);
      return;
    }

    const controller = new AbortController();
    setCompaniesLoadState("loading");
    setCompaniesSlow(false);
    setCompaniesError(null);
    setTenantError(null);

    runWithColdStartRetry((attemptSignal) => api.listCompanies(attemptSignal), {
      signal: controller.signal,
      onSlow: () => setCompaniesSlow(true),
    })
      .then((list) => {
        if (controller.signal.aborted) return;
        setCompanies(list);
        setSelectedCompanyId((prev) => syncSelectedCompanyId(list, prev));
        setCompaniesLoadState("loaded");
        setCompaniesSlow(false);
        setBackendStatus("ready");
        setBackendSlow(false);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setCompaniesLoadState("error");
        setCompaniesSlow(false);
        setCompaniesError(
          isTransientWakeupError(err) || isNetworkOrTransientError(err)
            ? COLD_START_TIMEOUT_MESSAGE
            : toUserFriendlyErrorMessage(err, "read", COLD_START_TIMEOUT_MESSAGE)
        );
      });

    return () => {
      controller.abort();
    };
  }, [session, api, companiesRetryCount]);

  // Load series, catalog, and receipt history whenever active RUC changes
  useEffect(() => {
    if (!session || !selectedCompanyId || companiesLoadState !== "loaded") return;
    if (!companies.some((c) => c.id === selectedCompanyId)) return;
    let cancelled = false;
    setLoadingTenantData(true);
    setTenantError(null);
    setSelectedReceipt(null);

    Promise.all([
      api.listSeries(selectedCompanyId),
      api.listProducts(selectedCompanyId),
      api.listReceipts(selectedCompanyId),
    ])
      .then(([series, prods, recs]) => {
        if (cancelled) return;
        setSeriesList(series);
        setProducts(prods);
        setReceipts(recs);
      })
      .catch((err) => {
        if (!cancelled) {
          setTenantError(toUserFriendlyErrorMessage(err, "read", "No se pudieron cargar los datos."));
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingTenantData(false);
      });

    return () => {
      cancelled = true;
    };
  }, [session, selectedCompanyId, companiesLoadState, companies, api]);

  async function handleLogin(email: string, password: string) {
    if (!supabase) {
      throw new Error("Configura VITE_SUPABASE_URL y VITE_SUPABASE_PUBLISHABLE_KEY en frontend/.env.");
    }
    try {
      const { error } = await supabase.auth.signInWithPassword({ email, password });
      if (error) {
        if (isNetworkOrTransientError(error)) {
          throw new Error(toUserFriendlyErrorMessage(error, "login"));
        }
        throw new Error("Correo o contraseña incorrectos.");
      }
    } catch (err) {
      if (isNetworkOrTransientError(err)) {
        throw new Error(toUserFriendlyErrorMessage(err, "login"));
      }
      throw err;
    }
  }

  const selectedCompany = useMemo(
    () => companies.find((c) => c.id === selectedCompanyId) ?? null,
    [companies, selectedCompanyId]
  );

  if (!authReady) {
    return (
      <div className="mx-auto max-w-lg px-4 pt-12">
        <ListSkeleton rows={3} />
      </div>
    );
  }

  if (!session) {
    return (
      <LoginView
        onLogin={handleLogin}
        configError={
          !isSupabaseConfigured
            ? "Falta configurar VITE_SUPABASE_URL y VITE_SUPABASE_PUBLISHABLE_KEY en frontend/.env."
            : null
        }
        serverStatus={backendStatus}
        showSlowWakeup={backendSlow}
        onRetryServer={() => setHealthRetryCount((n) => n + 1)}
      />
    );
  }

  const isLoadingInitialCompanies =
    companiesLoadState === "idle" || companiesLoadState === "loading";
  const showCompaniesWakeBanner = companiesSlow || (backendStatus === "waking" && backendSlow);

  return (
    <AppShell
      activeTab={activeTab}
      onSelectTab={(tab) => {
        setSelectedReceipt(null);
        setActiveTab(tab);
      }}
      companies={companies}
      selectedCompanyId={selectedCompanyId}
      onSelectCompany={(id) => {
        setSelectedCompanyId(id);
        saveStoredCompanyId(id);
      }}
      onSignOut={() => void handleSignOut()}
    >
      {isLoadingInitialCompanies ? (
        <div className="space-y-4">
          {showCompaniesWakeBanner && <ServerStatusBanner mode="waking" />}
          <ListSkeleton rows={4} />
        </div>
      ) : companiesLoadState === "error" ? (
        <ServerStatusBanner
          mode="error"
          errorMessage={companiesError}
          onRetry={() => setCompaniesRetryCount((n) => n + 1)}
        />
      ) : !selectedCompany ? (
        <div className="rounded-2xl border border-[#E5E5E5] bg-white p-5 text-sm text-[#525252]">
          <p className="font-medium text-[#111111]">No hay empresas registradas.</p>
          <p className="mt-2 font-mono text-xs text-[#666666]">
            python scripts/seed_beta_company.py
          </p>
        </div>
      ) : activeTab === "emit" ? (
        <EmitView
          api={api}
          company={selectedCompany}
          seriesList={seriesList}
          products={products}
          onReceiptIssued={(newReceipt) => {
            setReceipts((prev) => [newReceipt, ...prev]);
          }}
        />
      ) : activeTab === "history" ? (
        selectedReceipt ? (
          <ReceiptDetailView
            api={api}
            receipt={selectedReceipt}
            onBack={() => setSelectedReceipt(null)}
            onReceiptUpdated={(updated) => {
              setSelectedReceipt(updated);
              setReceipts((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
            }}
            onCreditNoteCreated={(creditNote, originalId) => {
              setReceipts((prev) => [
                creditNote,
                ...prev.map((r) => (r.id === originalId ? { ...r, is_voided: true } : r)),
              ]);
              setSelectedReceipt(creditNote);
            }}
          />
        ) : (
          <HistoryView
            receipts={receipts}
            loading={loadingTenantData}
            error={tenantError}
            onSelectReceipt={(r) => setSelectedReceipt(r)}
          />
        )
      ) : (
        <CatalogView
          api={api}
          companyId={selectedCompany.id}
          products={products}
          loading={loadingTenantData}
          onProductsChanged={setProducts}
        />
      )}
    </AppShell>
  );
}
