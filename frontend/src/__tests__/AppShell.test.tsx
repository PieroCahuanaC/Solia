import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AppShell } from "../components/AppShell";
import type { Company } from "../types/api";

const BETA_BANNER_TEXT =
  "MODO PRUEBA — Los comprobantes emitidos aquí van a SUNAT Beta y NO tienen validez tributaria.";

const betaCompany: Company = {
  id: "comp-beta",
  ruc: "20000000001",
  legal_name: "INVERSIONES HYCA C & H S.A.C.",
  trade_name: "COMERCIAL PIERO (BETA)",
  ubigeo: "150142",
  address: "AV. EL SOL 1450",
  department: "LIMA",
  province: "LIMA",
  district: "VILLA EL SALVADOR",
  address_type_code: "0000",
  sunat_env: "beta",
  sol_user: "MODDATOS",
  is_active: true,
};

const prodCompany: Company = {
  ...betaCompany,
  id: "comp-prod",
  ruc: "20123456789",
  trade_name: "COMERCIAL PIERO",
  sunat_env: "prod",
  sol_user: "SOLIAAPI",
};

const hycaCompany: Company = {
  ...prodCompany,
  id: "comp-hyca",
  ruc: "20613538918",
  legal_name: "INVERSIONES HYCA C & H S.A.C.",
  trade_name: "INVERSIONES HYCA",
};

const pieroCompany: Company = {
  ...prodCompany,
  id: "comp-piero",
  ruc: "20616686128",
  legal_name: "INVERSIONES PIERO H & C E.I.R.L.",
  trade_name: "INVERSIONES PIERO H & C E.I.R.L.",
};

describe("AppShell SUNAT Beta banner and company color identity", () => {
  it("renders the amber MODO PRUEBA banner when selected company sunat_env is beta and hides it for prod", () => {
    const { rerender } = render(
      <AppShell
        activeTab="emit"
        onSelectTab={vi.fn()}
        companies={[betaCompany, prodCompany]}
        selectedCompanyId={betaCompany.id}
        onSelectCompany={vi.fn()}
        onSignOut={vi.fn()}
      >
        <div>Contenido</div>
      </AppShell>
    );

    expect(screen.getByRole("status")).toHaveTextContent(BETA_BANNER_TEXT);

    rerender(
      <AppShell
        activeTab="emit"
        onSelectTab={vi.fn()}
        companies={[betaCompany, prodCompany]}
        selectedCompanyId={prodCompany.id}
        onSelectCompany={vi.fn()}
        onSignOut={vi.fn()}
      >
        <div>Contenido</div>
      </AppShell>
    );

    expect(screen.queryByText(BETA_BANNER_TEXT)).not.toBeInTheDocument();
  });

  it("applies distinct brand colors to the company selector for HYCA (emerald), PIERO (orange), and fallback (slate)", () => {
    const companies = [hycaCompany, pieroCompany, prodCompany];
    const { rerender } = render(
      <AppShell
        activeTab="emit"
        onSelectTab={vi.fn()}
        companies={companies}
        selectedCompanyId={hycaCompany.id}
        onSelectCompany={vi.fn()}
        onSignOut={vi.fn()}
      >
        <div>Contenido</div>
      </AppShell>
    );

    const select = screen.getByLabelText("Seleccionar empresa");
    expect(select).toHaveClass("bg-emerald-50", "border-emerald-400", "text-emerald-900");

    rerender(
      <AppShell
        activeTab="emit"
        onSelectTab={vi.fn()}
        companies={companies}
        selectedCompanyId={pieroCompany.id}
        onSelectCompany={vi.fn()}
        onSignOut={vi.fn()}
      >
        <div>Contenido</div>
      </AppShell>
    );
    expect(select).toHaveClass("bg-orange-50", "border-orange-400", "text-orange-900");

    rerender(
      <AppShell
        activeTab="emit"
        onSelectTab={vi.fn()}
        companies={companies}
        selectedCompanyId={prodCompany.id}
        onSelectCompany={vi.fn()}
        onSignOut={vi.fn()}
      >
        <div>Contenido</div>
      </AppShell>
    );
    expect(select).toHaveClass("bg-slate-50", "border-slate-300", "text-slate-900");
  });
});
