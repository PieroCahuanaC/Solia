import { FileText, History, LogOut, Package } from "lucide-react";
import type { ReactNode } from "react";

import type { Company } from "../types/api";

export type AppTab = "emit" | "history" | "catalog";

interface AppShellProps {
  activeTab: AppTab;
  onSelectTab: (tab: AppTab) => void;
  companies: Company[];
  selectedCompanyId: string | null;
  onSelectCompany: (companyId: string) => void;
  onSignOut: () => void;
  children: ReactNode;
}

interface CompanyTheme {
  select: string;
  dot: string;
  desktopActiveTab: string;
  mobileActiveTab: string;
}

const HYCA_RUC = "20613538918";
const PIERO_RUC = "20616686128";

function getCompanyTheme(ruc: string | undefined): CompanyTheme {
  if (ruc === HYCA_RUC) {
    return {
      select: "bg-emerald-50 border-emerald-400 text-emerald-900 focus:border-emerald-600",
      dot: "bg-emerald-600",
      desktopActiveTab: "bg-emerald-600 text-white",
      mobileActiveTab: "text-emerald-700 font-semibold",
    };
  }
  if (ruc === PIERO_RUC) {
    return {
      select: "bg-orange-50 border-orange-400 text-orange-900 focus:border-orange-600",
      dot: "bg-orange-600",
      desktopActiveTab: "bg-orange-600 text-white",
      mobileActiveTab: "text-orange-700 font-semibold",
    };
  }
  return {
    select: "bg-slate-50 border-slate-300 text-slate-900 focus:border-slate-500",
    dot: "bg-slate-500",
    desktopActiveTab: "bg-blue-600 text-white",
    mobileActiveTab: "text-blue-600 font-semibold",
  };
}

const TABS: ReadonlyArray<{ id: AppTab; label: string; icon: typeof FileText }> = [
  { id: "emit", label: "Emitir", icon: FileText },
  { id: "history", label: "Historial", icon: History },
  { id: "catalog", label: "Catálogo", icon: Package },
];

export function AppShell({
  activeTab,
  onSelectTab,
  companies,
  selectedCompanyId,
  onSelectCompany,
  onSignOut,
  children,
}: AppShellProps) {
  const selectedCompany =
    companies.find((company) => company.id === selectedCompanyId) ?? null;
  const isBetaMode = selectedCompany?.sunat_env?.toLowerCase() === "beta";
  const companyTheme = getCompanyTheme(selectedCompany?.ruc);

  return (
    <div className="min-h-screen bg-[#F7F7F5] text-[#111111]">
      {/* Prominent top bar + sticky Beta mode banner */}
      <header className="sticky top-0 z-20 border-b border-[#E5E5E5] bg-white">
        <div className="mx-auto flex h-16 max-w-lg items-center justify-between gap-2 px-3 sm:max-w-2xl sm:gap-3 sm:px-4">
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <span className="shrink-0 text-base font-bold tracking-tight text-[#111111]">
              Solia
            </span>
            {companies.length > 0 && (
              <div className="relative min-w-0 flex-1 sm:w-[300px] sm:flex-none">
                <span
                  aria-hidden="true"
                  className={`pointer-events-none absolute left-3 top-1/2 h-2.5 w-2.5 -translate-y-1/2 rounded-full ${companyTheme.dot}`}
                />
                <select
                  aria-label="Seleccionar empresa"
                  title={
                    selectedCompany
                      ? `${selectedCompany.trade_name} (${selectedCompany.ruc})`
                      : undefined
                  }
                  value={selectedCompanyId ?? ""}
                  onChange={(e) => onSelectCompany(e.target.value)}
                  className={`min-h-[42px] w-full truncate rounded-xl border-2 py-2 pl-7 pr-2.5 text-sm font-bold outline-none transition-colors ${companyTheme.select}`}
                >
                  {companies.map((company) => (
                    <option key={company.id} value={company.id}>
                      {company.trade_name}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-1">
            <nav aria-label="Navegación principal" className="hidden items-center gap-1 sm:flex">
              {TABS.map((tab) => {
                const isActive = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => onSelectTab(tab.id)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                      isActive
                        ? companyTheme.desktopActiveTab
                        : "text-[#666666] hover:bg-[#F2F2EE] hover:text-[#111111]"
                    }`}
                  >
                    {tab.label}
                  </button>
                );
              })}
            </nav>

            <button
              type="button"
              onClick={onSignOut}
              aria-label="Cerrar sesión"
              title="Cerrar sesión"
              className="flex h-10 w-10 items-center justify-center rounded-lg text-[#666666] transition-colors hover:bg-[#F2F2EE] hover:text-[#111111]"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>

        {isBetaMode && (
          <div
            role="status"
            className="border-t border-[#FCD34D] bg-[#FEF3C7] px-4 py-2 text-center text-xs font-medium text-[#78350F]"
          >
            MODO PRUEBA — Los comprobantes emitidos aquí van a SUNAT Beta y NO tienen validez
            tributaria.
          </div>
        )}
      </header>

      {/* Main single-column content */}
      <main className="mx-auto max-w-lg px-4 pb-24 pt-5 sm:pb-10">{children}</main>

      {/* Mobile bottom 3-tab navigation bar */}
      <nav
        aria-label="Navegación inferior"
        className="safe-pb fixed inset-x-0 bottom-0 z-20 border-t border-[#E5E5E5] bg-white sm:hidden"
      >
        <div className="mx-auto grid max-w-lg grid-cols-3">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => onSelectTab(tab.id)}
                className={`flex flex-col items-center justify-center gap-1 py-2.5 text-xs transition-colors ${
                  isActive ? companyTheme.mobileActiveTab : "font-medium text-[#737373]"
                }`}
              >
                <Icon className="h-5 w-5" strokeWidth={isActive ? 2.3 : 1.75} />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>
      </nav>
    </div>
  );
}
