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

  return (
    <div className="min-h-screen bg-[#F7F7F5] text-[#111111]">
      {/* Slim top bar + sticky Beta mode banner */}
      <header className="sticky top-0 z-20 border-b border-[#E5E5E5] bg-white">
        <div className="mx-auto flex h-14 max-w-lg items-center justify-between gap-3 px-4 sm:max-w-2xl">
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <span className="shrink-0 text-base font-semibold tracking-tight text-[#111111]">
              Solia
            </span>
            {companies.length > 0 && (
              <select
                aria-label="Seleccionar empresa"
                title={
                  selectedCompany
                    ? `${selectedCompany.trade_name} (${selectedCompany.ruc})`
                    : undefined
                }
                value={selectedCompanyId ?? ""}
                onChange={(e) => onSelectCompany(e.target.value)}
                className="min-w-0 flex-1 truncate rounded-lg border border-[#E5E5E5] bg-[#F7F7F5] px-2.5 py-1.5 text-xs font-medium text-[#111111] outline-none focus:border-[#111111] sm:flex-none sm:max-w-[300px]"
              >
                {companies.map((company) => (
                  <option key={company.id} value={company.id}>
                    {company.trade_name}
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="flex items-center gap-1">
            <nav aria-label="Navegación principal" className="hidden items-center gap-1 sm:flex">
              {TABS.map((tab) => {
                const isActive = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => onSelectTab(tab.id)}
                    className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors ${
                      isActive
                        ? "bg-[#111111] text-white"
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
              className="flex h-9 w-9 items-center justify-center rounded-lg text-[#666666] transition-colors hover:bg-[#F2F2EE] hover:text-[#111111]"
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
                className={`flex flex-col items-center justify-center gap-1 py-2.5 text-xs font-medium transition-colors ${
                  isActive ? "text-[#111111]" : "text-[#737373]"
                }`}
              >
                <Icon className="h-5 w-5" strokeWidth={isActive ? 2.2 : 1.75} />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>
      </nav>
    </div>
  );
}
