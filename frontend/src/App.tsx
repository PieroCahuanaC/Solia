import type { Session } from "@supabase/supabase-js";
import { useCallback, useEffect, useMemo, useState } from "react";

import { AppShell, type AppTab } from "./components/AppShell";
import { CatalogView } from "./components/CatalogView";
import { EmitView } from "./components/EmitView";
import { HistoryView } from "./components/HistoryView";
import { ListSkeleton } from "./components/ListSkeleton";
import { LoginView } from "./components/LoginView";
import { ReceiptDetailView } from "./components/ReceiptDetailView";
import { createSoliaApiClient } from "./lib/api";
import { isSupabaseConfigured, supabase } from "./lib/supabase";
import type { Company, DocumentSeries, Product, Receipt } from "./types/api";

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [authReady, setAuthReady] = useState(!isSupabaseConfigured);

  const [activeTab, setActiveTab] = useState<AppTab>("emit");
  const [companies, setCompanies] = useState<Company[]>([]);
  const [selectedCompanyId, setSelectedCompanyId] = useState<string | null>(null);
  const [loadingCompanies, setLoadingCompanies] = useState(false);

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

  // Load multi-RUC companies when authenticated
  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    setLoadingCompanies(true);
    setTenantError(null);
    api
      .listCompanies()
      .then((list) => {
        if (cancelled) return;
        setCompanies(list);
        setSelectedCompanyId((prev) =>
          prev && list.some((c) => c.id === prev) ? prev : (list[0]?.id ?? null)
        );
      })
      .catch((err) => {
        if (!cancelled) {
          setTenantError(err instanceof Error ? err.message : "No se pudieron cargar las empresas.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingCompanies(false);
      });
    return () => {
      cancelled = true;
    };
  }, [session, api]);

  // Load series, catalog, and receipt history whenever active RUC changes
  useEffect(() => {
    if (!session || !selectedCompanyId) return;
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
          setTenantError(err instanceof Error ? err.message : "Error al cargar los datos.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingTenantData(false);
      });

    return () => {
      cancelled = true;
    };
  }, [session, selectedCompanyId, api]);

  async function handleLogin(email: string, password: string) {
    if (!supabase) {
      throw new Error("Configura VITE_SUPABASE_URL y VITE_SUPABASE_PUBLISHABLE_KEY en frontend/.env.");
    }
    const { error } = await supabase.auth.signInWithPassword({ email, password });
    if (error) {
      throw new Error("Correo o contraseña incorrectos.");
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
      />
    );
  }

  return (
    <AppShell
      activeTab={activeTab}
      onSelectTab={(tab) => {
        setSelectedReceipt(null);
        setActiveTab(tab);
      }}
      companies={companies}
      selectedCompanyId={selectedCompanyId}
      onSelectCompany={(id) => setSelectedCompanyId(id)}
      onSignOut={() => void handleSignOut()}
    >
      {loadingCompanies ? (
        <ListSkeleton rows={4} />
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
